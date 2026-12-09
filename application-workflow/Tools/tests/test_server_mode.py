"""Tests for tracker_tool's server mode and local_checks (migration Phase 2).

On a server that runs tracker_tool for a candidate's database tracker, the tool must never read or write files on the server's own
disk: SERVER_MODE turns those steps off (the Resume Path checks, the file-path step of edit, init). The checks that read the
candidate's own disk run on the candidate's computer first, through local_checks, with the same refusals as today. Also pins that
main() still parses and runs exactly as before (build_parser + run_args). Offline, temporary folders, synthetic data only.

  python Tools/tests/test_server_mode.py      prints "all tests passed"
"""
import contextlib, io, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(HERE, "golden"))
sys.path.insert(0, HERE)
import openpyxl
import tracker_tool as T
import fixtures as F

FAIL = []


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


@contextlib.contextmanager
def server_mode():
    T.SERVER_MODE = True
    try:
        yield
    finally:
        T.SERVER_MODE = False


@contextlib.contextmanager
def no_disk_checks():
    """os.path.isdir / isfile raise: proves the server-mode code path never looks at the disk for a Resume Path."""
    real = os.path.isdir, os.path.isfile

    def boom(*_a, **_k):
        raise AssertionError("looked at the disk")
    os.path.isdir, os.path.isfile = boom, boom
    try:
        yield
    finally:
        os.path.isdir, os.path.isfile = real


def cell(path, job, col):
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        ws = wb[T.MASTER]
        it = ws.iter_rows(values_only=True)
        head = [T.norm(h) for h in next(it)]
        for r in it:
            if T.text(r[head.index("job id")]).upper() == job:
                return r[head.index(T.norm(col))]
    finally:
        wb.close()


def test_main_unchanged():
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        rc1, out1 = F.run(T, d, "summary", t)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc2 = T.run_args(T.build_parser().parse_args(["summary", t]))
        check("main = build_parser + run_args", (rc1, out1) == (rc2, buf.getvalue()), (out1, buf.getvalue()))
        bad = T.build_parser(allow_abbrev=False)
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                bad.parse_args(["set", t, "JOB-1001", "--no", "x"])  # --no would abbreviate --note
            check("allow_abbrev=False refuses an abbreviated option", False)
        except SystemExit as e:
            check("allow_abbrev=False refuses an abbreviated option", e.code == 2, e.code)


def test_server_mode_no_disk():
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        with server_mode(), no_disk_checks():
            rc, out = F.run(T, d, "set", t, "JOB-1002", "--set", r"Resume Path=C:\Docs\Resumes\JOB-1002",
                            "--set", "Resume Filename=x.docx")
        check("server mode: a Windows path is stored without a disk check", rc == 0, out)
        check("server mode: the path is stored as given", cell(t, "JOB-1002", "Resume Path") == r"C:\Docs\Resumes\JOB-1002",
              cell(t, "JOB-1002", "Resume Path"))
        with server_mode(), no_disk_checks():
            rc, out = F.run(T, d, "set", t, "JOB-1003", "--set", "Resume Path=/home/someone/Resumes/JOB-1003")
        check("server mode: a POSIX path is stored too", rc == 0, out)
        with server_mode(), no_disk_checks():
            rc, out = F.run(T, d, "set", t, "JOB-1004", "--set", "Resume Path=https://example.com/r/1004")
        check("server mode: a link is kept", rc == 0 and cell(t, "JOB-1004", "Resume Path") == "https://example.com/r/1004", out)
        with server_mode(), no_disk_checks():
            rc, out = F.run(T, d, "edit", t, "JOB-1005", "--set", r"Resume Path=C:\Docs\Resumes\JOB-1005\cv.docx")
        check("server mode: edit stores the path as given (the client keeps only the folder)",
              rc == 0 and cell(t, "JOB-1005", "Resume Path") == r"C:\Docs\Resumes\JOB-1005\cv.docx", out)


def test_server_mode_refusals():
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        with server_mode(), no_disk_checks():
            rc, out = F.run(T, d, "set", t, "JOB-1002", "--set", "Resume Path=Resumes/x")
        check("server mode: a relative path is refused as before", rc == 2 and out.startswith("REFUSED: Resume Path must be the full path"), out)
        with server_mode(), no_disk_checks():
            rc, out = F.run(T, d, "set", t, "JOB-1002", "--set", "Resume Filename=Only_A_Name.docx")
        check("server mode: a Resume Filename alone is recorded, the path not searched on the server",
              rc == 0 and 'Resume Path not filled: give it with --set "Resume Path=<full path>"' in out, out)
        with server_mode():
            rc, out = F.run(T, d, "init", "--name", "Server Two", "--folder", d)
        check("server mode: init refused", rc == 2 and out.strip() == "REFUSED: A database tracker is made by import, not init. Nothing was changed.", out)
        check("server mode: init wrote nothing", not os.path.exists(os.path.join(d, "Master Job Tracker - Server_Two.xlsx")))


def test_server_mode_refuses_import_feed():
    """On the server a feed comes only from the owner's feed recording (apply_feed with the feed as data), never from a workbook a
    candidate sends: a sent workbook could name jobs that are in other candidates' trackers."""
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        f = F.build_feed(T, d)
        before = open(t, "rb").read()
        with server_mode():
            rc, out = F.run(T, d, "import-feed", t, "--feed", f, "--after", "JOB-1012")
        check("server mode: import-feed refused", rc == 2 and out.strip() ==
              "REFUSED: On the server, new jobs come from the feed the owner records; import-feed is not run here. Nothing was changed.", out)
        check("server mode: import-feed changed nothing", open(t, "rb").read() == before)
        rc, out = F.run(T, d, "import-feed", t, "--feed", f, "--after", "JOB-1012", "--dry-run")
        check("outside server mode: import-feed still runs", rc == 0, out)


def expected_out(case):
    with open(os.path.join(HERE, "golden", "expected.json"), encoding="utf-8") as f:
        return json.load(f)[case]["out"]


def test_local_checks_same_refusals():
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        rdir = os.path.join(d, F.RESUME_DIR)
        cases = [("set refused: resume folder missing", ["set", t, "JOB-1002", "--set", f"Resume Path={d}/no such folder"]),
                 ("set refused: resume file not in the folder", ["set", t, "JOB-1002", "--set", "Resume Filename=Not_There.docx",
                                                                 "--set", f"Resume Path={rdir}"])]
        for name, argv in cases:
            try:
                T.local_checks(argv, lambda job, col: "")
                got = None
            except T.Refused as e:
                got = ("REFUSED: " + str(e))
            for p in (d, os.path.realpath(d)):
                got = got.replace(p, "<DIR>").replace(p.replace("\\", "/"), "<DIR>") if got else got
            got = got.replace("\\", "/") if got else got
            check(f"local_checks: {name}", [got] == expected_out(name), got)


def test_local_checks_rewrites():
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        rdir = os.path.join(d, F.RESUME_DIR)
        full = os.path.join(rdir, F.RESUME_FILE)
        asked = []

        def current(job, col):
            asked.append((job, col))
            return F.RESUME_FILE
        got = T.local_checks(["set", t, "job-1002", "--set", f"Resume Path={full}"], current)
        check("local_checks: a file path becomes its folder", got == ["set", t, "job-1002", "--set", f"Resume Path={os.path.normpath(rdir)}"], got)
        check("local_checks: the Resume Filename is read from the tracker when not given", asked == [("JOB-1002", "Resume Filename")], asked)
        asked.clear()
        got = T.local_checks(["set", t, "JOB-1002", f"--set=Resume Filename={F.RESUME_FILE}", f"--set=resume path={rdir}"], current)
        check("local_checks: --set=... form, filename from the arguments",
              got == ["set", t, "JOB-1002", f"--set=Resume Filename={F.RESUME_FILE}", f"--set=resume path={os.path.normpath(rdir)}"] and not asked,
              (got, asked))
        got = T.local_checks(["edit", t, "JOB-1002", "--set", f"Resume Path={full}"], current)
        check("local_checks: edit keeps the folder of a file path", got == ["edit", t, "JOB-1002", "--set", f"Resume Path={os.path.dirname(os.path.normpath(full))}"], got)
        got = T.local_checks(["edit", t, "JOB-1002", "--set", "Resume Path=C:/not/here"], current)
        check("local_checks: edit does not check a folder (as today)", got[-1] == "Resume Path=C:/not/here", got)
        for argv in (["summary", t], ["set", t, "JOB-1002", "--note", "hello"], ["get", t, "JOB-1002"], ["set", t, "JOB-1002", "--set", "Resume Path=https://example.com/x"]):
            check(f"local_checks: unchanged {argv[0]}", T.local_checks(argv, current) == argv, T.local_checks(argv, current))
        bad = ["set", t]  # argparse refuses it: local_checks leaves it to the server, which gives argparse's own refusal
        check("local_checks: arguments argparse refuses are returned unchanged", T.local_checks(bad, current) == bad)


def test_local_checks_finds_resume():
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        import resume_path
        rdir = os.path.join(d, F.RESUME_DIR)
        real = resume_path.find_resumes
        resume_path.find_resumes = lambda job, filename: [os.path.join(rdir, filename)] if filename == F.RESUME_FILE else []
        try:
            got = T.local_checks(["set", t, "JOB-1002", "--set", f"Resume Filename={F.RESUME_FILE}"], lambda j, c: "")
            check("local_checks: a Resume Filename alone gets the one folder that holds it",
                  got == ["set", t, "JOB-1002", "--set", f"Resume Filename={F.RESUME_FILE}", "--set", f"Resume Path={rdir}"], got)
            got = T.local_checks(["set", t, "JOB-1002", "--set", "Resume Filename=Nowhere.docx"], lambda j, c: "")
            check("local_checks: no folder found leaves the arguments as they are",
                  got == ["set", t, "JOB-1002", "--set", "Resume Filename=Nowhere.docx"], got)
        finally:
            resume_path.find_resumes = real


def feed_data(path):
    """A feed workbook as RowsFeed's data (what the publisher sends when it records feed jobs on the platform)."""
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        it = wb[T.MASTER].iter_rows(values_only=True)
        cols = list(next(it))
        rows = [list(r) for r in it]
        jit = wb[T.JDS].iter_rows(values_only=True)
        jcols = list(next(jit))
        jd = {r[0]: dict(zip(jcols, r)) for r in jit if r and r[0]}
    finally:
        wb.close()
    return cols, rows, jd


def test_apply_feed_from_rows():
    """apply_feed with the feed given as data gives what import-feed gives from the workbook: the same output and the same tracker."""
    with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
        t1, t2 = F.build_tracker(T, d1, empty=True), F.build_tracker(T, d2, empty=True)
        f1 = F.build_feed(T, d1)
        rc, out1 = F.run(T, d1, "import-feed", t1, "--feed", f1, "--after", "JOB-1012")
        cols, rows, jd = feed_data(f1)
        buf = io.StringIO()
        tr = T.open_tracker(t2, write=True)
        try:
            with contextlib.redirect_stdout(buf):
                T.apply_feed(tr, T.RowsFeed(cols, rows, jd), after_id="JOB-1012")
        finally:
            tr.close()
            T.close_all()
        first = out1.splitlines()[0]
        check("apply_feed from data: same result line as import-feed", buf.getvalue().splitlines() == [first], (buf.getvalue(), out1))
        snap = lambda p, d: {k: v for k, v in __import__("test_golden").snapshot(p, d).items()}
        check("apply_feed from data: same tracker as import-feed", snap(t1, d1) == snap(t2, d2))
        buf = io.StringIO()
        tr = T.open_tracker(t2, write=True)
        try:
            with contextlib.redirect_stdout(buf):
                T.apply_feed(tr, T.RowsFeed(cols, rows, jd))
        finally:
            tr.close()
            T.close_all()
        check("apply_feed from data again: no new jobs", buf.getvalue().startswith("No new jobs"), buf.getvalue())


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                import traceback
                FAIL.append(f"{name}: {type(e).__name__}: {e}\n{traceback.format_exc()[-800:]}")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
