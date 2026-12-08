"""Dice in database mode (migration Phase 3): the tracker is on the platform. read_jobs reads it through the platform, and flush sends the
queued results there, where Dice's own rules (tracker_io.write_items) apply them. Here a fake platform runs write_items on the database
tracker in this process (TRACKER_TEST_DATABASE_URL; those tests are skipped without it). The result must equal the workbook path's for the
same queue, and the queue is cleared only for what the platform confirms. Synthetic data only."""
import os
import sys
import unittest
from pathlib import Path

import openpyxl

from helpers import TempDir, job, make_tracker
from dice_apply_common import Refused
import tracker_io as T

AW_TOOLS = Path(__file__).resolve().parents[3] / "application-workflow" / "Tools"
sys.path.append(str(AW_TOOLS))
sys.path.append(str(AW_TOOLS / "tests" / "golden"))
import platform_client  # noqa: E402
import tracker_store  # noqa: E402

DB_URL = os.environ.get("TRACKER_TEST_DATABASE_URL")
FIELDS = ("Pipeline Status", "Applied Date", "Resume Path", "Resume Filename", "Notes")


def rows_of(head, rows):
    return {r[head.index("Job ID")]: {f: str(r[head.index(f)] or "") for f in FIELDS} for r in rows}


def workbook_rows(path):
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        it = wb["Master Tracker"].iter_rows(values_only=True)
        head = [str(h) for h in next(it)]
        return rows_of(head, [list(r) for r in it if r and r[0]])
    finally:
        wb.close()


class FakePlatform:
    """platform_client as Dice sees it; the platform side runs Dice's write_items on db:<candidate>."""
    PlatformError = platform_client.PlatformError

    def __init__(self, candidate="dice", down=False):
        self.candidate, self.down, self.sent = candidate, down, []

    def backend(self):
        return "db"

    def _store(self, write=False):
        return tracker_store.open_store("db:" + self.candidate, write=write, source="dice-auto-apply")

    def table(self):
        if self.down:
            raise platform_client.PlatformError("The platform could not be reached (x). Nothing was changed.")
        st = self._store()
        try:
            head, it = st.table("Master Tracker")
            return list(head), [["" if v is None else str(v) for v in r] for r in it]
        finally:
            st.close()

    def dice(self, items):
        self.sent.append(items)
        if self.down:
            raise platform_client.PlatformError("The platform could not be reached (x). Nothing was changed.")
        done, dropped, report = T.write_items(lambda: self._store(write=True), items)
        return {"done": done, "dropped": dropped, "report": report}


def queue(rt):
    T.queue_add(rt, "JOB-1", "applied", "Applied on Dice by dice-auto-apply with r1.docx.", resume_path="C:/r/r1.docx",
                resume_filename="r1.docx", applied_date="2026-11-02")
    T.queue_add(rt, "JOB-2", "applied", "Applied on Dice by dice-auto-apply.", applied_date="2026-11-02")  # user status kept
    T.queue_add(rt, "JOB-3", "note", "A note only.")
    T.queue_add(rt, "JOB-99", "applied", "Not in the tracker.")                                             # dropped


class OfflineDbMode(unittest.TestCase):
    def setUp(self):
        self.tmp = TempDir()
        self.d = self.tmp.__enter__()
        self.rt = self.d / "rt"
        self.rt.mkdir()

    def tearDown(self):
        T.PLATFORM = None
        self.tmp.__exit__()

    def test_platform_down_keeps_the_queue(self):
        T.PLATFORM = FakePlatform(down=True)
        queue(self.rt)
        with self.assertRaises(Refused) as e:
            T.flush("ignored.xlsx", self.rt)
        self.assertIn("could not be reached", str(e.exception))
        self.assertEqual(len(T.queue_items(self.rt)), 4)
        self.assertIn("could not be reached", T.try_flush("ignored.xlsx", self.rt))

    def test_only_what_the_platform_confirms_leaves_the_queue(self):
        class Partial(FakePlatform):
            def dice(self, items):
                return {"done": [items[0]["id"], "not-an-id-of-ours"], "dropped": [], "report": ["x"]}
        T.PLATFORM = Partial()
        queue(self.rt)
        first = T.queue_items(self.rt)[0]["id"]
        n, rep = T.flush("ignored.xlsx", self.rt)
        self.assertEqual((n, rep), (1, ["x"]))
        self.assertNotIn(first, [i["id"] for i in T.queue_items(self.rt)])
        self.assertEqual(len(T.queue_items(self.rt)), 3)

    def test_a_long_queue_goes_in_parts(self):
        """The platform takes at most 500 items per request: a longer queue (a few offline days) is sent in parts, each removed from
        the queue once confirmed, so it never stalls (review I1)."""
        class Limited(FakePlatform):
            def dice(self, items):
                self.sent.append(len(items))
                if len(items) > 500:
                    raise platform_client.PlatformError("Send between 1 and 500 items.")
                return {"done": [i["id"] for i in items], "dropped": [], "report": []}
        T.PLATFORM = Limited()
        for n in range(1201):
            T.queue_add(self.rt, f"JOB-{n + 1}", "note", "x")
        n, rep = T.flush("ignored.xlsx", self.rt)
        self.assertEqual(n, 1201)
        self.assertEqual(T.queue_items(self.rt), [])
        self.assertTrue(all(k <= T.PLATFORM_BATCH for k in T.PLATFORM.sent), T.PLATFORM.sent)

    def test_db_mode_needs_no_workbook(self):
        """In database mode the tracker is on the platform: Dice runs even when the old workbook is gone (pre-merge review F5)."""
        import argparse
        import dice_apply
        missing = str(self.d / "gone" / "Master Job Tracker - X.xlsx")
        T.PLATFORM = FakePlatform()
        self.assertEqual(str(dice_apply.tracker_path(argparse.Namespace(tracker=missing))), str(Path(missing)))

        class Excel(FakePlatform):
            def backend(self):
                return "excel"
        T.PLATFORM = Excel()
        with self.assertRaises(Exception) as e:
            dice_apply.tracker_path(argparse.Namespace(tracker=missing))
        self.assertIn("Tracker not found", str(e.exception))

    def test_excel_mode_unchanged(self):
        class Excel(FakePlatform):
            def backend(self):
                return "excel"

            def dice(self, items):
                raise AssertionError("sent in Excel mode")
        T.PLATFORM = Excel()
        path = make_tracker(self.d / "Master Job Tracker - Test.xlsx", [job(n) for n in range(1, 3)])
        T.queue_add(self.rt, "JOB-1", "note", "on the workbook")
        self.assertEqual(T.flush(path, self.rt)[0], 1)
        self.assertEqual(len(T.read_jobs(path)), 2)


@unittest.skipUnless(DB_URL, "TRACKER_TEST_DATABASE_URL not set")
class DbModeLikeWorkbook(unittest.TestCase):
    def setUp(self):
        import db_backend as DB
        self.tmp = TempDir()
        d = self.tmp.__enter__()
        self.rt_wb, self.rt_db = d / "rt_wb", d / "rt_db"
        self.rt_wb.mkdir()
        self.rt_db.mkdir()
        jobs = [job(n, **({"Resume Path": "C:/keep/me.docx"} if n == 3 else {})) for n in range(1, 5)]
        self.wb = make_tracker(d / "Master Job Tracker - Test.xlsx", jobs)
        w = openpyxl.load_workbook(self.wb)
        w["Master Tracker"].cell(3, 17).value = "SKIPPED"  # JOB-2: a status the candidate set
        w.save(self.wb)
        self.db_copy = make_tracker(d / "Master Job Tracker - Copy.xlsx", jobs)
        w = openpyxl.load_workbook(self.db_copy)
        w["Master Tracker"].cell(3, 17).value = "SKIPPED"
        w.save(self.db_copy)
        DB.load(str(self.db_copy), candidate="dice")
        T.PLATFORM = FakePlatform("dice")

    def tearDown(self):
        T.PLATFORM = None
        self.tmp.__exit__()

    def test_same_result_as_the_workbook(self):
        queue(self.rt_wb)
        queue(self.rt_db)
        T.PLATFORM = FakePlatform("dice")
        n_db, rep_db = T.flush("ignored.xlsx", self.rt_db)
        T.PLATFORM = type("Excel", (), {"backend": lambda self: "excel"})()
        n_wb, rep_wb = T.flush(self.wb, self.rt_wb)
        self.assertEqual((n_db, sorted(rep_db)), (n_wb, sorted(rep_wb)))
        T.PLATFORM = FakePlatform("dice")
        head, rows = T.PLATFORM.table()
        self.assertEqual(rows_of(head, rows), workbook_rows(self.wb))
        self.assertEqual(T.queue_items(self.rt_db), [])

    def test_read_jobs_from_the_platform(self):
        T.PLATFORM = FakePlatform("dice")
        on_db = T.read_jobs("ignored.xlsx")
        T.PLATFORM = type("Excel", (), {"backend": lambda self: "excel"})()
        self.assertEqual([{k: v for k, v in j.items()} for j in on_db], T.read_jobs(self.wb))


if __name__ == "__main__":
    unittest.main()
