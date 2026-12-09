"""Golden tests for tracker_io.flush() (migration Phase 0, P0.2): Dice's own tracker writer, run on the same synthetic fixture tracker
as application-workflow's golden tests (application-workflow/Tools/tests/golden/fixtures.py), with "today" fixed. For each case the
number written, the report lines and every cell that changed are compared with golden_io_expected.json.

Also checks that Dice's copy of the tracker rules still agrees with tracker_tool.py where both define them (status ranks, the columns
Dice needs, the Notes line format).

  python -m unittest discover -s Tools/tests                                   (with the other Dice tests)
  set GOLDEN_UPDATE=1 && python -m unittest Tools/tests/test_golden_io.py      records new expected results; review the diff first

Offline; temporary folders only.
"""
import datetime as _real
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import openpyxl

HERE = Path(__file__).resolve().parent
DICE_TOOLS = HERE.parent
AW_TOOLS = HERE.parents[2] / "application-workflow" / "Tools"
EXPECTED = HERE / "golden_io_expected.json"
sys.path.insert(0, str(DICE_TOOLS))
import tracker_io as IO  # noqa: E402


def _load(name, path):
    """Load a module by file path under a unique name (this folder has its own fixtures/ directory)."""
    if str(AW_TOOLS) not in sys.path:
        sys.path.append(str(AW_TOOLS))  # appended, so Dice's own modules win any name clash
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TT = _load("aw_tracker_tool_for_golden_io", AW_TOOLS / "tracker_tool.py")
F = _load("aw_golden_fixtures_for_golden_io", AW_TOOLS / "tests" / "golden" / "fixtures.py")
DB = _load("aw_golden_db_for_golden_io", AW_TOOLS / "tests" / "golden" / "db_backend.py")  # the tracker in a local test database
TODAY = F.FIXED_TODAY.isoformat()

# (case name, queued items: (job, kind, note, applied_date, resume_path, resume_filename))
CASES = {
    "applied on a REVIEW job": [("JOB-1001", "applied", "Applied on Dice by dice-auto-apply with Golden_1001.docx.", F.day(-1),
                                 "C:/Resumes/Cloud/Client 1001", "Golden_1001.docx")],
    "applied keeps a SKIPPED status the candidate set": [("JOB-1007", "applied", "Applied on Dice by dice-auto-apply.", F.day(-1), None, None)],
    "applied keeps a CLOSED status": [("JOB-1008", "applied", "Applied on Dice by dice-auto-apply.", F.day(-1), None, None)],
    "applied on a job already APPLIED": [("JOB-1006", "applied", "Applied on Dice by dice-auto-apply.", F.day(-1), None, None)],
    "applied keeps an existing Resume Path": [("JOB-1003", "applied", "Applied on Dice by dice-auto-apply.", F.day(-1),
                                               "C:/Somewhere/Else", "Other.docx")],
    "note only": [("JOB-1012", "note", "Dice: posting closed before apply.", None, None, None)],
    "unknown job is dropped": [("JOB-9999", "applied", "Applied on Dice by dice-auto-apply.", F.day(-1), None, None)],
    "the same note is written once": [("JOB-1002", "note", "Dice: easy apply unavailable.", None, None, None),
                                      ("JOB-1002", "note", "Dice: easy apply unavailable.", None, None, None)],
}
CASES["one save for a batch"] = [it for name in ("applied on a REVIEW job", "note only", "unknown job is dropped") for it in CASES[name]]


def _cell(v, d):
    if isinstance(v, (_real.datetime, _real.date)):
        return v.isoformat()
    if isinstance(v, str) and d in v:
        return v.replace(d, "<DIR>").replace("\\", "/")
    return v


def snapshot(path, d):
    wb = openpyxl.load_workbook(path)
    snap = {}
    for ws in wb.worksheets:
        head = [c.value for c in ws[1]] if ws.max_row else []
        for row in ws.iter_rows():
            for c in row:
                if c.value is not None:
                    h = head[c.column - 1] if c.column - 1 < len(head) and head[c.column - 1] else f"col{c.column}"
                    snap[f"{ws.title}!{c.row}:{h}"] = _cell(c.value, d)
    wb.close()
    return snap


def run_case(items):
    real_dt = TT.dt
    TT.dt = F.fixed_datetime_module()  # the fixture builder runs tracker_tool init
    try:
        with tempfile.TemporaryDirectory() as d, mock.patch.object(IO, "today", lambda: TODAY):
            path = F.build_tracker(TT, d)
            rt = Path(d) / "rt"
            rt.mkdir()
            for job, kind, note, applied, rpath, rfile in items:
                IO.queue_add(rt, job, kind, note, applied_date=applied, resume_path=rpath, resume_filename=rfile)
            before = snapshot(path, d)
            with mock.patch.object(IO, "save_atomic", wraps=IO.save_atomic) as saver:
                n, report = IO.flush(path, rt)
            after = snapshot(path, d)
            keys = sorted(set(before) | set(after))
            return {"written": n, "saves": saver.call_count, "report": report, "queue_left": len(IO.queue_items(rt)),
                    "changes": {k: [before.get(k), after.get(k)] for k in keys if before.get(k) != after.get(k)}}
    finally:
        TT.dt = real_dt


class GoldenTrackerIO(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.results = {name: run_case(items) for name, items in CASES.items()}
        if os.environ.get("GOLDEN_UPDATE") == "1":
            EXPECTED.write_text(json.dumps(cls.results, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        cls.expected = json.loads(EXPECTED.read_text(encoding="utf-8")) if EXPECTED.exists() else None

    def test_every_case_matches_its_expected_result(self):
        self.assertIsNotNone(self.expected, "no expected results yet: run with GOLDEN_UPDATE=1 and review them")
        self.assertEqual(sorted(self.expected), sorted(self.results), "cases added or removed: run with GOLDEN_UPDATE=1 and review")
        for name in self.results:
            with self.subTest(case=name):
                self.assertEqual(json.loads(json.dumps(self.results[name])), self.expected[name])

    def test_queue_is_emptied_and_one_save_per_flush(self):
        for name, r in self.results.items():
            with self.subTest(case=name):
                self.assertEqual((r["queue_left"], r["saves"]), (0, 1))


def run_case_db(items):
    """The same case with the fixture tracker copied into the test database (migration Phase 1: flush() writes through tracker_store)."""
    real_dt = TT.dt
    TT.dt = F.fixed_datetime_module()
    try:
        with tempfile.TemporaryDirectory() as d, mock.patch.object(IO, "today", lambda: TODAY):
            target = DB.load(F.build_tracker(TT, d))
            rt = Path(d) / "rt"
            rt.mkdir()
            for job, kind, note, applied, rpath, rfile in items:
                IO.queue_add(rt, job, kind, note, applied_date=applied, resume_path=rpath, resume_filename=rfile)
            before = DB.snapshot(target, _cell, d)
            n, report = IO.flush(target, rt)
            after = DB.snapshot(target, _cell, d)
            keys = sorted(set(before) | set(after))
            return {"written": n, "report": report, "queue_left": len(IO.queue_items(rt)),
                    "changes": {k: [before.get(k), after.get(k)] for k in keys if before.get(k) != after.get(k)}}
    finally:
        TT.dt = real_dt


@unittest.skipIf(DB.why_not(), f"database: {DB.why_not()}")
class GoldenTrackerIODatabase(unittest.TestCase):
    """Every case again on the database: the same count, report lines and changed cells as the workbook's expected results."""
    maxDiff = None

    def test_every_case_matches_on_the_database(self):
        expected = json.loads(EXPECTED.read_text(encoding="utf-8"))
        for name, items in CASES.items():
            with self.subTest(case=name):
                want = {k: v for k, v in expected[name].items() if k != "saves"}  # the workbook's save count; the database has no file
                self.assertEqual(json.loads(json.dumps(run_case_db(items))), want)


class SameRulesAsTrackerTool(unittest.TestCase):
    """Dice keeps its own copy of these rules (tracker_io.py's header note); they must not drift from tracker_tool.py."""

    def test_status_ranks_match(self):
        self.assertEqual(IO.RANK, TT.RANK)

    def test_columns_dice_needs_are_in_the_template(self):
        wb = openpyxl.load_workbook(os.path.join(TT.APP_FOLDER, TT.TEMPLATE_NAME), read_only=True)
        head = [str(c or "") for c in next(wb[TT.MASTER].iter_rows(max_row=1, values_only=True))]
        wb.close()
        self.assertEqual([c for c in IO.REQUIRED if c not in head], [])

    def test_notes_lines_use_the_same_date_prefix(self):
        changes = run_case(CASES["note only"])["changes"]
        notes = [v[1] for k, v in changes.items() if k.endswith(":Notes")]
        self.assertTrue(notes and all(re.search(r"(^|\n)\d{4}-\d{2}-\d{2}: ", n) for n in notes), notes)
        self.assertTrue(TT.DATE_START.match(f"{TODAY}: x"))


if __name__ == "__main__":
    unittest.main()
