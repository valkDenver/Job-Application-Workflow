"""Database mode of tracker_tool and resume_path (migration Phase 3). In database mode a command goes to the platform, which runs it in
SERVER_MODE on the candidate's database tracker. Here a fake platform runs it in this process on db:golden, so every golden case must give
its expected output and changes, with the checks that read the candidate's own disk (Resume Path) still run first, locally. The golden
database part needs TRACKER_TEST_DATABASE_URL (skipped otherwise); the rest is offline. Synthetic data only.

  python Tools/tests/test_db_mode.py      prints "all tests passed"
"""
import contextlib, io, json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(HERE, "golden"))
sys.path.insert(0, HERE)
import tracker_tool as T
import platform_client
import fixtures as F
import db_backend as DB
import test_golden as G

FAIL = []
P6_LINE = "Your new jobs arrive in your portal on their own; nothing to import.\n"


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:600] if detail else ""))


class FakePlatform:
    """The platform as the client sees it: run() executes the command on db:<candidate> in SERVER_MODE, as the server does."""
    PlatformError = platform_client.PlatformError

    def __init__(self, mode="db", candidate="golden", d=None, fail=None):
        self.mode, self.candidate, self.d, self.fail, self.calls = mode, candidate, d, fail, []

    def backend(self):
        return self.mode

    def run(self, argv):
        self.calls.append(list(argv))
        if self.fail:
            raise platform_client.PlatformError(self.fail)
        a = T.build_parser(allow_abbrev=False).parse_args([argv[0], "db:" + self.candidate] + list(argv[2:]))
        saved = T.TRACKER_TXT, T.FEED_TXT, T.SERVER_MODE
        T.TRACKER_TXT, T.FEED_TXT = os.path.join(self.d, "srv_tracker_path.txt"), os.path.join(self.d, "srv_feed_path.txt")
        T.SERVER_MODE = True
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = T.run_args(a)
        finally:
            T.TRACKER_TXT, T.FEED_TXT, T.SERVER_MODE = saved
        return rc, buf.getvalue()


def run_main(client, d, *argv):
    """tracker_tool's main on the candidate's computer (tracker_path.txt and feed_path.txt inside d)."""
    saved = T.TRACKER_TXT, T.FEED_TXT
    T.TRACKER_TXT, T.FEED_TXT = os.path.join(d, "tracker_path.txt"), os.path.join(d, "feed_path.txt")
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = T.main(list(argv), client=client)
    finally:
        T.TRACKER_TXT, T.FEED_TXT = saved
    return rc, buf.getvalue()


def test_excel_mode_never_sends():
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        client = FakePlatform(mode="excel", d=d, fail="must not be called")
        rc, out = run_main(client, d, "get", t, "JOB-1003")
        check("excel mode: runs on the workbook as today", rc == 0 and "JOB-1003" in out and not client.calls, (rc, out[:200], client.calls))


def test_db_mode_local_parts():
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        client = FakePlatform(d=d, fail="should not be reached")
        rc, out = run_main(client, d, "import-feed", t, "--feed", os.path.join(d, "feed.xlsx"))
        check("import-feed: the P6 line, exit 0, nothing sent", (rc, out) == (0, P6_LINE) and not client.calls, (rc, out))
        rc, out = run_main(client, d, "init", "--name", "Server Two", "--folder", d)
        check("init: refused locally", rc == 2 and out == "REFUSED: Your tracker is on your portal; init is not needed.\n"
              and not client.calls, (rc, out))
        reader = FakePlatform(d=d)  # local_checks reads the job's Resume Filename with get; the change itself is never sent
        if not DB.why_not():
            DB.load(t)
            rc, out = run_main(reader, d, "set", t, "JOB-1002", "--set", "Resume Path=Resumes/x")
            check("a Resume Path check refuses locally; only a get is sent", rc == 2 and out.startswith("REFUSED: Resume Path must be the full path")
                  and [c[0] for c in reader.calls] in ([], ["get"]), (rc, out, reader.calls))
        rc, out = run_main(client, d, "get", t, "JOB-1003")
        check("a platform failure is one REFUSED line", (rc, out) == (2, "REFUSED: should not be reached\n"), (rc, out))
        client.calls.clear()
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                run_main(client, d, "get", t)
            check("argparse errors stay local", False)
        except SystemExit as e:
            check("argparse errors stay local (exit 2, nothing sent)", e.code == 2 and not client.calls, client.calls)


def test_golden_cases_in_db_mode():
    why = DB.why_not()
    if why:
        print(f"(golden cases in database mode skipped: {why})")
        return
    with open(G.EXPECTED, encoding="utf-8") as f:
        expected = json.load(f)
    n = 0
    for name, args in G.CASES:
        if name in G.EXCEL_ONLY:
            continue
        real_dt = T.dt
        T.dt = F.fixed_datetime_module()
        try:
            with tempfile.TemporaryDirectory() as d:
                tracker = F.build_tracker(T, d, empty=name in G.EMPTY_TRACKER_CASES, retired=name in G.RETIRED_CASES,
                                         more=name in G.MORE_CASES, short_ranges=name in G.SHORT_RANGE_CASES)
                feed = F.build_feed(T, d)
                target = DB.load(tracker)
                before = DB.snapshot(target, G.cell_text, d)
                argv = [a.replace("{T}", tracker).replace("{F}", feed).replace("{RESUME_DIR}", os.path.join(d, F.RESUME_DIR))
                        .replace("{D}", d) for a in args]
                rc, out = run_main(FakePlatform(d=d), d, *argv)
                got = json.loads(json.dumps({"rc": rc, "out": G.norm_out(out, d), "changes": G.changes(before, DB.snapshot(target, G.cell_text, d))}))
        finally:
            T.dt = real_dt
        if args[0] == "import-feed":
            e = {"rc": 0, "out": G.norm_out(P6_LINE, "no-such-folder"), "changes": {}}
        else:
            e = dict(expected[name], changes=G.data_sheets(expected[name]["changes"]))
        if got != e:
            diff = [f"{k}: expected {e.get(k)!r} got {got.get(k)!r}" for k in sorted(set(e) | set(got)) if e.get(k) != got.get(k)]
            FAIL.append(f"{name} (db mode): " + "\n    ".join(x[:700] for x in diff))
        n += 1
    check("every case ran", n == len(G.CASES) - len(G.EXCEL_ONLY), n)


def test_feed_with_industry_columns_in_db():
    """A feed with Industry and Industry Need (industry tags), recorded the way the portal records feeds (apply_feed with the feed as
    data), adds both columns to a database tracker; their values are kept in jobs.extra, so the database schema is unchanged. Needs
    TRACKER_TEST_DATABASE_URL (skipped otherwise, like the golden cases)."""
    why = DB.why_not()
    if why:
        print(f"(industry columns in database mode skipped: {why})")
        return
    import tracker_store as S
    with tempfile.TemporaryDirectory() as d:
        target = DB.load(F.build_tracker(T, d))
        cols = ["Job ID", "Priority", "Job Title", "Job URL", "Pipeline Status", "Visa", "Industry", "Industry Need"]
        rows = [["JOB-1101", "Tier 1", "Analyst 1101", "https://example.com/jobs/1101", "REVIEW", "Not stated",
                 "Banking & Financial Services; Healthcare (Provider / EHR) (Preferred)", "Required"],
                ["JOB-1102", "Tier 2", "Analyst 1102", "https://example.com/jobs/1102", "REVIEW", "Not stated", "", "None"]]
        jd = {"JOB-1101": {"Job ID": "JOB-1101", "Job Title": "Analyst 1101", "Full Job Description": "Made-up description 1101"}}
        buf = io.StringIO()
        tr = T.open_tracker(target, write=True)
        try:
            with contextlib.redirect_stdout(buf):
                T.apply_feed(tr, T.RowsFeed(cols, rows, jd), from_id="JOB-1101")
        finally:
            tr.close()
            T.close_all()
        out = buf.getvalue()
        check("db industry: both jobs added and the columns named", out.startswith("Added 2 job(s)") and "Industry, Industry Need." in out, out)
        st = S.open_store(target)
        try:
            head, it = st.table(S.MASTER)
            got = {r[head.index("Job ID")]: r for r in it}
            extra = st.conn.execute("select extra from jobs where owner is null and job_id = %s", ("JOB-1101",)).fetchone()[0]
        finally:
            st.close()
            S.close_all()
        check("db industry: the two columns at the end of the Master Tracker", list(head[-2:]) == ["Industry", "Industry Need"], head[-4:])
        a, b = got.get("JOB-1101"), got.get("JOB-1102")
        ii, ni = head.index("Industry"), head.index("Industry Need")
        check("db industry: the values read back by name", a and b and a[ni] == "Required" and b[ni] == "None"
              and a[ii] == "Banking & Financial Services; Healthcare (Provider / EHR) (Preferred)" and not b[ii], (a, b))
        check("db industry: kept in jobs.extra (no schema change)", S.norm("Industry Need") in (extra or {}) and S.norm("Industry") in (extra or {}),
              extra)


def test_resume_path_companies():
    """resume_path names the job folder from the tracker's Company and Staffing Company: in database mode from the platform (get), never
    from a workbook that is no longer kept up to date."""
    import resume_path as RP

    class Gets:
        PlatformError = platform_client.PlatformError

        def __init__(self, answer):
            self.answer, self.calls = answer, []

        def backend(self):
            return "db"

        def run(self, argv):
            self.calls.append(argv)
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
    real = T.open_read
    T.open_read = lambda p: (_ for _ in ()).throw(AssertionError("opened the workbook"))
    try:
        c = Gets((0, "== JOB-1003 (Master Tracker row) ==\nCompany: Client 1003 Inc\nStaffing Company: Shared Staffing LLC\n"))
        got = RP.job_companies("C:/x/tracker.xlsx", "JOB-1003", client=c)
        check("resume_path: companies from the platform", got == ("Client 1003 Inc", "Shared Staffing LLC") and c.calls == [["get", "C:/x/tracker.xlsx", "JOB-1003"]], (got, c.calls))
        for answer, want in (((2, "REFUSED: JOB-1999 is not in the Master Tracker.\n"), "JOB-1999 was not found in the tracker."),
                             (platform_client.PlatformError("The platform could not be reached (x). Nothing was changed."), "could not be reached")):
            try:
                RP.job_companies("t", "JOB-1999", client=Gets(answer))
                check(f"resume_path refusal {want}", False)
            except RP.Refused as e:
                check(f"resume_path refusal {want}", want in str(e), str(e))
    finally:
        T.open_read = real


def test_option_before_the_tracker():
    """The tracker is whichever argument argparse took as the tracker, wherever it stands; it is never sent (review M2)."""
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)

        class Rec(FakePlatform):
            def run(self, argv):
                self.calls.append(list(argv))
                return 0, "ok" + chr(10)
        c = Rec(d=d)
        rc, out = run_main(c, d, "related", "--limit", "3", t, "JOB-1003")
        sent = c.calls[-1]
        check("an option before the tracker: kept, and the path is not sent", rc == 0 and t not in sent[2:] and sent[0] == "related"
              and "--limit" in sent and "3" in sent and "JOB-1003" in sent, sent)


def test_switch_overridden_for_tests():
    """TRACKER_BACKEND=excel wins over platform.json, so a test run never reaches a real platform (review I2b)."""
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "platform.json"), "w", encoding="utf-8") as f:
            f.write('{"tracker_backend": "db"}')
        saved = os.environ.pop("TRACKER_BACKEND", None)
        try:
            check("the switch file says db", platform_client.backend(d) == "db")
            os.environ["TRACKER_BACKEND"] = "excel"
            check("TRACKER_BACKEND=excel overrides it", platform_client.backend(d) == "excel")
        finally:
            os.environ.pop("TRACKER_BACKEND", None)
            if saved is not None:
                os.environ["TRACKER_BACKEND"] = saved
    check("the golden fixtures set it for every test run", os.environ.get("TRACKER_BACKEND") == "excel")


def test_every_test_file_stays_in_excel_mode():
    """Every test file that runs the tools sets TRACKER_BACKEND=excel (directly or through the golden fixtures), so a test run on a
    computer in database mode never reaches a real platform (pre-merge review, I2b follow-up)."""
    import glob
    exempt = {"test_platform_client.py", "test_viewer_portal.py", "test_viewer_industry.py", "test_viewer_hints.py",
              "test_portal_only_texts.py"}  # the switch's own tests; reads of the page; reads of the texts
    missing = []
    for f in sorted(glob.glob(os.path.join(HERE, "test_*.py"))):
        name = os.path.basename(f)
        s = open(f, encoding="utf-8").read()
        if name not in exempt and "import fixtures" not in s and 'os.environ["TRACKER_BACKEND"] = "excel"' not in s:
            missing.append(name)
    check("every test file is in Excel mode", not missing, missing)


def test_helper_refuses_in_db_mode():
    """In database mode the local viewer helper would show a workbook that is no longer kept up to date: it refuses to start and points
    to the portal (review I2)."""
    import tracker_server as TS
    with tempfile.TemporaryDirectory() as d:
        t = F.build_tracker(T, d)
        try:
            TS.main([t, "--no-browser"], client=FakePlatform(d=d))
            check("helper refused in db mode", False)
        except SystemExit as e:
            check("helper refused in db mode, pointing to the portal", "portal" in str(e.code) and "database mode" not in str(e.code), e.code)


def test_resume_path_keeps_the_platforms_refusal():
    import resume_path as RP

    class Down(FakePlatform):
        def run(self, argv):
            return 2, "REFUSED: The tracker could not be read (database). Nothing was changed." + chr(10)
    try:
        RP.job_companies("t", "JOB-1003", client=Down())
        check("resume_path: a platform refusal", False)
    except RP.Refused as e:
        check("resume_path: a refusal other than 'not in the tracker' is said as it is (review M12)", "could not be read" in str(e), str(e))


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                import traceback
                FAIL.append(f"{name}: {type(e).__name__}: {e}\n{traceback.format_exc()[-900:]}")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
