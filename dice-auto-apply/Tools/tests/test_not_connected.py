"""Portal-only Dice (Excel retirement, step 1): without a portal connection (platform_client.backend() == "none") every command that
needs the tracker stops with the plain not-connected line (exit 3), and the old workbook a stale tracker_path.txt still names is
never read or written. stop keeps working."""
import argparse
import hashlib
import os
import unittest
from pathlib import Path
from unittest import mock

import test_cli as TC  # its CLI.setUp builds a runtime folder, a config copy, resumes and a tracker; reused, not inherited
from helpers import job
import dice_apply as D
import tracker_io as T
import platform_client


class NotConnected:
    class PlatformError(Exception):
        pass

    def backend(self):
        return "none"

    def table(self, *a, **k):
        raise AssertionError("the platform must not be called")

    dice = table


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class Unconnected(unittest.TestCase):
    def setUp(self):
        TC.CLI.setUp(self)
        self.saved_env = os.environ.pop("TRACKER_BACKEND", None)
        self.saved_platform, T.PLATFORM = T.PLATFORM, NotConnected()
        txt = Path(self.tracker).parent / "tracker_path.txt"  # Dice's own copy, still naming the old workbook
        txt.write_text(str(self.tracker), encoding="utf-8")
        self.txt = mock.patch.object(D, "TRACKER_TXT", txt)
        self.txt.start()
        self.before = digest(self.tracker)

    def tearDown(self):
        self.txt.stop()
        T.PLATFORM = self.saved_platform
        if self.saved_env is not None:
            os.environ["TRACKER_BACKEND"] = self.saved_env
        TC.CLI.tearDown(self)

    def refused(self, argv):
        rc, out = TC.run(argv)
        self.assertEqual(rc, 3, (argv, out))
        self.assertIn(platform_client.NOT_CONNECTED, out, argv)
        self.assertEqual(digest(self.tracker), self.before, argv)

    def test_tracker_path_refuses(self):
        with self.assertRaises(D.Usage) as e:
            D.tracker_path(argparse.Namespace(tracker=None))
        self.assertEqual(str(e.exception), platform_client.NOT_CONNECTED)

    def test_read_and_flush_refuse(self):
        with self.assertRaises(T.Refused) as e:
            T.read_jobs(self.tracker)
        self.assertEqual(str(e.exception), platform_client.NOT_CONNECTED)
        with self.assertRaises(T.Refused):
            T.flush(self.tracker, self.rt)  # an empty queue too
        T.queue_add(self.rt, "JOB-1", "note", "never written to the workbook")
        with self.assertRaises(T.Refused):
            T.flush(self.tracker, self.rt)
        self.assertEqual(digest(self.tracker), self.before)

    def test_commands_refuse(self):
        T.queue_add(self.rt, "JOB-1", "note", "never written to the workbook")
        for argv in (["plan"], ["round"], ["run", "--mode", "dry-run"], ["sync-tracker"], ["status"]):
            self.refused(argv)

    def test_report_refuses_once_there_is_a_round(self):
        run = self.rt / "runs" / "2026-12-12_0900"
        run.mkdir(parents=True)
        (run / "summary.txt").write_text("RUN: 0 submitted\n", encoding="utf-8")
        (run / "results.jsonl").write_text("", encoding="utf-8")
        with mock.patch.object(D, "latest_run", lambda rt: run):
            self.refused(["report"])

    def test_stop_still_works(self):
        rc, out = TC.run(["stop"])
        self.assertEqual(rc, 0, out)

    def test_doctor_says_not_connected(self):
        with mock.patch("subprocess.run"):
            rc, out = TC.run(["doctor"])
        self.assertIn("not connected", out)
        self.assertIn("/connect", out)
        self.assertEqual(digest(self.tracker), self.before)


class MaintainerScript(unittest.TestCase):
    def test_make_test_tracker_works_on_workbooks(self):
        """make_test_tracker.py reads a workbook copy of TestSample on the maintainer's PC: it forces TRACKER_BACKEND=excel before it
        imports the tracker code, so the portal-only switch never refuses it."""
        src = (Path(__file__).resolve().parent / "make_test_tracker.py").read_text(encoding="utf-8")
        at = src.find('os.environ["TRACKER_BACKEND"] = "excel"')
        self.assertNotEqual(at, -1)
        self.assertLess(at, src.find("import tracker_io"))


if __name__ == "__main__":
    unittest.main()
