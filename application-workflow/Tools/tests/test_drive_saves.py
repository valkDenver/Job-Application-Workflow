"""Tests for saves that Google Drive for desktop sees as edits: the tracker, the viewer's .seen.json and the sent-email
check's .sendcheck.json are rewritten in place (the same file, nothing else created or removed in their folder),
because Drive sends a file that is replaced by a renamed copy to the owner's trash. Offline, temporary folders.

  python Tools/tests/test_drive_saves.py      prints "all tests passed"
"""
import contextlib, io, json, os, sys, tempfile
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import openpyxl
import tracker_tool as T
import tracker_server as S

FAIL = []


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


def run(d, *args):
    saved = T.TRACKER_TXT
    T.TRACKER_TXT = os.path.join(d, "tracker_path.txt")
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = T.main(list(args))
    finally:
        T.TRACKER_TXT = saved
    return rc, buf.getvalue()


def tracker(d):
    run(d, "init", "--name", "Drive Test", "--folder", d)
    p = os.path.join(d, "Master Job Tracker - Drive_Test.xlsx")
    wb = openpyxl.load_workbook(p)
    ws = wb[T.MASTER]
    head = [c.value for c in ws[1]]
    ws.cell(2, head.index("Job ID") + 1).value = "JOB-1001"
    ws.cell(2, head.index("Pipeline Status") + 1).value = "REVIEW"
    wb.save(p)
    return p


def temp_copies():
    return {f for f in os.listdir(tempfile.gettempdir()) if f.startswith("trk_") and f.endswith(".xlsx")}


def test_tracker_saved_in_place():
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d)
        before, ident, copies = sorted(os.listdir(d)), os.stat(p).st_ino, temp_copies()
        rc, o = run(d, "set", p, "JOB-1001", "--note", "saved in place")
        check("set succeeds", rc == 0, o)
        check("the tracker is the same file (not replaced)", os.stat(p).st_ino == ident)
        check("nothing else created or removed next to the tracker", sorted(os.listdir(d)) == before, os.listdir(d))
        check("no temporary copy left behind", temp_copies() == copies, temp_copies() - copies)
        ws = openpyxl.load_workbook(p)[T.MASTER]
        head = [c.value for c in ws[1]]
        check("the change is in the workbook", "saved in place" in str(ws.cell(2, head.index("Notes") + 1).value))


def test_failed_write_keeps_the_new_copy():
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d)
        copies = temp_copies()
        real = os.fsync

        def broken(fd):
            raise OSError("disk went away")
        os.fsync = broken
        try:
            rc, o = run(d, "set", p, "JOB-1001", "--note", "x")
        finally:
            os.fsync = real
        kept = temp_copies() - copies
        check("a failed write is refused", rc != 0 and "stopped partway" in o, o)
        check("the complete new copy is kept and named", len(kept) == 1 and next(iter(kept)) in o, (kept, o))
        for f in kept:
            os.remove(os.path.join(tempfile.gettempdir(), f))


def test_sendcheck_written_in_place():
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d)
        import datetime as dt
        day = (dt.date.today() - dt.timedelta(days=2)).isoformat()
        wb = openpyxl.load_workbook(p)
        ws = wb[T.MASTER]
        head = [c.value for c in ws[1]]
        for i in (2, 3):
            for k, v in {"Job ID": f"JOB-100{i}", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": f"r{i}@agency{i}.com",
                         "Email Drafted Date": day + " (no resume)"}.items():
                ws.cell(i, head.index(k) + 1).value = v
        wb.save(p)
        state = os.path.splitext(p)[0] + ".sendcheck.json"
        rc, o = run(d, "unsent", p, "--days", "14", "--limit", "1", "--rotate")
        check("the first run writes the state file", rc == 0 and os.path.exists(state), o)
        before, ident = sorted(os.listdir(d)), os.stat(state).st_ino
        rc, o = run(d, "unsent", p, "--days", "14", "--limit", "1", "--rotate")
        check("the state file is the same file (not replaced)", os.stat(state).st_ino == ident)
        check("no .tmp next to the state file", sorted(os.listdir(d)) == before, os.listdir(d))
        check("both recruiters remembered", len(json.load(open(state, encoding="utf-8"))["checked"]) == 2, open(state, encoding="utf-8").read())


def test_seen_written_in_place():
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d)
        saved = dict(S.STATE)
        S.STATE["path"] = p
        try:
            S.add_seen(["JOB-1001"], {"JOB-1001": "REVIEW"})
            before, ident = sorted(os.listdir(d)), os.stat(S.seen_path()).st_ino
            n = S.add_seen(["JOB-1002"], {"JOB-1001": "APPLIED", "JOB-1002": "REVIEW"})
            check("the seen file is the same file (not replaced)", os.stat(S.seen_path()).st_ino == ident)
            check("no .tmp next to the seen file", sorted(os.listdir(d)) == before, os.listdir(d))
            check("both jobs seen", n == 2 and S.read_seen() == ["JOB-1001", "JOB-1002"], S.read_seen())
            check("the first status is kept", S.read_base() == {"JOB-1001": "REVIEW", "JOB-1002": "REVIEW"}, S.read_base())
        finally:
            S.STATE.clear()
            S.STATE.update(saved)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:")
        for f in FAIL:
            print(" -", f)
        sys.exit(1)
    print("all tests passed")
