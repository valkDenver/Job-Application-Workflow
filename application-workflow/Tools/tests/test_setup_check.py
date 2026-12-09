"""Tests for Tools/setup_check.py. Offline, temporary folders; never installs anything and never touches the real tracker_path.txt.

  python Tools/tests/test_setup_check.py      prints "all tests passed"
"""
import contextlib, io, os, re, shutil, sys, tempfile
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
FOLDER = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import openpyxl
import setup_check as S

FAIL = []
TEMPLATE = os.path.join(FOLDER, "Master Job Tracker - TEMPLATE.xlsx")


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:400] if detail else ""))


def clean_copy(src, dst):
    """The template with its EXAMPLE rows deleted, as a candidate's own tracker."""
    wb = openpyxl.load_workbook(src)
    for s in ("Master Tracker", "JD Store", "Excluded Jobs"):
        ws = wb[s]
        for row in range(ws.max_row, 1, -1):
            if str(ws.cell(row, 1).value or "").strip().upper() == "EXAMPLE":
                ws.delete_rows(row)
    wb.save(dst)


def run(d, *args):
    """Runs main() with the folder constants pointed at <d>; returns (exit code, output)."""
    saved = S.FOLDER, S.TRACKER_TXT
    S.FOLDER, S.TRACKER_TXT = d, os.path.join(d, "tracker_path.txt")
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = S.main(list(args))
    finally:
        S.FOLDER, S.TRACKER_TXT = saved
    return rc, buf.getvalue()


class Platform:
    """platform_client as setup_check sees it."""
    import platform_client as _pc
    PlatformError = _pc.PlatformError

    def __init__(self, mode, answer=None):
        self.mode, self.answer, self.sent = mode, answer, []

    def backend(self):
        return self.mode

    def me(self):
        self.sent.append("me")
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def run_with(d, client, *args):
    saved = S.PLATFORM
    S.PLATFORM = client
    try:
        return run(d, *args)
    finally:
        S.PLATFORM = saved


def test_database_mode_reported():
    with tempfile.TemporaryDirectory() as d:
        mine = os.path.join(d, "Master Job Tracker - Mine.xlsx")
        clean_copy(TEMPLATE, mine)
        excel = Platform("excel")
        rc, out = run_with(d, excel, "--tracker", mine)
        check("excel mode: nothing sent, no platform line", not excel.sent and "platform" not in out.lower(), out)
        ok = Platform("db", {"candidate": "alex", "name": "Alex"})
        rc, out = run_with(d, ok, "--tracker", mine)
        check("db mode: the platform answers as the candidate", "tracker: on the platform, as alex (database mode)" in out and ok.sent == ["me"], out)
        check("db mode: the workbook is not checked", "Google Drive" not in out, out)
        down = Platform("db", Platform.PlatformError("The platform could not be reached (x). Nothing was changed; try again when you are online."))
        rc, out = run_with(d, down, "--tracker", mine)
        check("db mode: a platform that does not answer is a problem to fix", rc == 1 and "could not be reached" in out, out)
        unset = Platform("db", Platform.PlatformError("Database mode needs these user environment variables: PLATFORM_KEY"))
        rc, out = run_with(d, unset, "--tracker", mine)
        check("db mode: missing settings are named", rc == 1 and "PLATFORM_KEY" in out, out)


def test_db_mode_tracker_path_missing_is_a_fix():
    """Database mode (Phase 4, gate finding 1): the candidate skills and Dice's doctor stop without tracker_path.txt, so it must say
    platform there (the tools ignore its content in database mode)."""
    with tempfile.TemporaryDirectory() as d:
        rc, out = run_with(d, Platform("db", {"candidate": "alex", "name": "Alex"}))
        check("db mode, no tracker_path.txt: a FIX line naming it", "FIX  tracker_path.txt" in out and "--fix" in out, out)
        check("db mode, no --fix: nothing written", not os.path.exists(os.path.join(d, "tracker_path.txt")))


def test_db_mode_fix_writes_platform():
    with tempfile.TemporaryDirectory() as d:
        rc, out = run_with(d, Platform("db", {"candidate": "alex", "name": "Alex"}), "--fix")
        got = open(os.path.join(d, "tracker_path.txt"), encoding="utf-8").read()
        check("db mode --fix: tracker_path.txt says platform", got == S.PLATFORM_TRACKER + "\n", repr(got))
        check("db mode --fix: the line is OK", "OK   tracker_path.txt: platform" in out, out)
        rc, out = run_with(d, Platform("db", {"candidate": "alex", "name": "Alex"}))
        check("db mode, already right: OK without --fix", "OK   tracker_path.txt: platform" in out and "FIX  tracker_path.txt" not in out, out)


def test_db_mode_keeps_a_workbook_path():
    """A candidate who moved keeps their old workbook path until --fix; --fix replaces it and says the workbook is no longer used."""
    with tempfile.TemporaryDirectory() as d:
        old = os.path.join(d, "Master Job Tracker - Alex.xlsx")
        open(os.path.join(d, "tracker_path.txt"), "w", encoding="utf-8").write(old + "\n")
        rc, out = run_with(d, Platform("db", {"candidate": "alex", "name": "Alex"}))
        check("db mode, a workbook path: FIX, file unchanged", "FIX  tracker_path.txt" in out
              and open(os.path.join(d, "tracker_path.txt"), encoding="utf-8").read().strip() == old, out)
        rc, out = run_with(d, Platform("db", {"candidate": "alex", "name": "Alex"}), "--fix")
        check("db mode --fix: replaced by platform", open(os.path.join(d, "tracker_path.txt"), encoding="utf-8").read().strip() == "platform")
        check("db mode --fix: says the old workbook is no longer used", old in out and "no longer used" in out, out)
    with tempfile.TemporaryDirectory() as d:
        run_with(d, Platform("db", PlatformErrorFor("down")), "--fix")
        check("db mode --fix while the platform does not answer: nothing written", not os.path.exists(os.path.join(d, "tracker_path.txt")))


def PlatformErrorFor(text):
    return Platform.PlatformError(text)


def test_tracker_checks():
    with tempfile.TemporaryDirectory() as d:
        renamed = os.path.join(d, "Master Job Tracker - Me.xlsx")
        shutil.copy(TEMPLATE, renamed)
        check("EXAMPLE rows are reported", "EXAMPLE rows left on Master Tracker, JD Store, Excluded Jobs" in S.check_tracker(renamed), S.check_tracker(renamed))
        check("the template itself is refused", "TEMPLATE" in S.check_tracker(TEMPLATE))
        for name in ("Master Job Tracker - SHARED.xlsx", "Master Job Tracker - LIVE.xlsx", "Job Feed - pm-ba-h1b.xlsx"):
            p = os.path.join(d, name); shutil.copy(TEMPLATE, p)
            check("feed or publisher file refused: " + name, "not your own" in S.check_tracker(p), S.check_tracker(p))
        mine = os.path.join(d, "Master Job Tracker - Mine.xlsx")
        clean_copy(TEMPLATE, mine)
        check("a clean tracker passes", S.check_tracker(mine) == "", S.check_tracker(mine))
        check("a missing file is reported", S.check_tracker(os.path.join(d, "nope.xlsx")) == "file not found")


def test_fix_saves_tracker_path_and_profile_checks():
    with tempfile.TemporaryDirectory() as d:
        mine = os.path.join(d, "Master Job Tracker - Mine.xlsx")
        clean_copy(TEMPLATE, mine)
        rc, out = run(d, "--tracker", mine)
        check("without --fix nothing is saved", not os.path.exists(os.path.join(d, "tracker_path.txt")) and "add --fix" in out, out)
        rc, out = run(d, "--tracker", mine, "--fix")
        check("--fix saves the tracker", open(os.path.join(d, "tracker_path.txt"), encoding="utf-8").read().strip() == mine, out)
        rc, out = run(d)
        check("saved tracker is used", "OK   tracker: " + mine in out, out)
        check("no profile is reported", "FIX  Candidate Profile  ->  none yet" in out, out)
        shutil.copy(os.path.join(FOLDER, "Candidate Profile - TEMPLATE.txt"), os.path.join(d, "Candidate Profile - TEMPLATE.txt"))
        prof = os.path.join(d, "Candidate Profile - Me.txt")
        shutil.copy(os.path.join(FOLDER, "Candidate Profile - TEMPLATE.txt"), prof)
        rc, out = run(d)
        check("blank Name is reported (TEMPLATE ignored)", "FIX  Candidate Profile: Candidate Profile - Me.txt" in out, out)
        text = open(prof, encoding="utf-8").read().replace("Name: [Full name]", "Name: Test Person")
        open(prof, "w", encoding="utf-8").write(text)
        rc, out = run(d)
        check("Name alone is not enough", "FIX  Candidate Profile: Candidate Profile - Me.txt" in out and "profile_check.py" in out, out)
        sys.path.insert(0, HERE)
        import test_profile_check as TP
        open(prof, "w", encoding="utf-8").write(TP.clean_unused(TP.fill(TP.TEMPLATE, TP.three_employers())))
        rc, out = run(d)
        check("a profile ready for resumes passes", "OK   Candidate Profile: Candidate Profile - Me.txt" in out, out)
        shutil.copy(prof, os.path.join(d, "Candidate Profile - Other.txt"))
        rc, out = run(d)
        check("two profiles need --profile", "more than one" in out, out)
        rc, out = run(d, "--profile", prof)
        check("--profile picks one", "OK   Candidate Profile: Candidate Profile - Me.txt" in out, out)


def test_tracker_must_be_in_google_drive():
    check("Windows Drive path", S.in_google_drive(r"G:\My Drive\Job Application Workflow\Master Job Tracker - A.xlsx"))
    check("Mac Drive path", S.in_google_drive("/Users/a/Library/CloudStorage/GoogleDrive-a@gmail.com/My Drive/Job Application Workflow/t.xlsx"))
    check("local folder is not Drive", not S.in_google_drive(r"C:\Users\a\Documents\Job-Application-Workflow\application-workflow\t.xlsx"))
    with tempfile.TemporaryDirectory() as d:
        local = os.path.join(d, "Master Job Tracker - Local.xlsx")
        clean_copy(TEMPLATE, local)
        rc, out = run(d, "--tracker", local)
        check("local tracker gets a FIX", "FIX  tracker is in Google Drive" in out and S.SHARE_WITH in out, out)
        drive = os.path.join(d, "My Drive", "Job Application Workflow")
        os.makedirs(drive)
        mine = os.path.join(drive, "Master Job Tracker - Drive.xlsx")
        clean_copy(TEMPLATE, mine)
        rc, out = run(d, "--tracker", mine)
        check("Drive tracker passes", "OK   tracker is in Google Drive" in out, out)



def test_tracker_compared_with_the_template():
    sys.path.insert(0, TOOLS)
    import tracker_tool as T
    with tempfile.TemporaryDirectory() as d:
        mine = os.path.join(d, "Master Job Tracker - Mine.xlsx")
        clean_copy(TEMPLATE, mine)
        wb = openpyxl.load_workbook(mine)
        ws = wb["Master Tracker"]
        heads = [c.value for c in ws[1]]
        ws.delete_cols(heads.index("Reply Date") + 1)
        ws.delete_cols(heads.index("Seniority") + 1)
        ws.cell(2, 1).value, ws.cell(2, heads.index("Pipeline Status") + 1).value = "JOB-1001", "FOLLOW-UP"
        wb.save(mine)
        msg = S.check_tracker(mine)
        check("missing template columns name add-columns", "Seniority, Reply Date" in msg and "add-columns" in msg, msg)
        check("a job still in a retired status names extend-ranges", "retired status (FOLLOW-UP)" in msg and "extend-ranges" in msg, msg)
        saved = T.TRACKER_TXT
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                T.main(["add-columns", mine]); T.main(["extend-ranges", mine])
        finally:
            T.TRACKER_TXT = saved
        check("after add-columns and extend-ranges the tracker is up to date", S.check_tracker(mine) == "", S.check_tracker(mine))


# ---- --connect and --disconnect (clipboard, credential store and platform are stand-ins)
import base64, hashlib, json
import platform_connect as PC

SECRET, KEY = "s3cret-value-xyz", "key-value-abc"


def setup_text(sha=None, **over):
    data = {"url": "https://tracker.example.com", "client_id": "cid-1", "client_secret": SECRET, "key": KEY,
            "candidate": "alex", "imported_sha256": sha}
    data.update(over)
    raw = base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
    return PC.PREFIX + raw


class Connect:
    """Stand-in for platform_connect: a clipboard and a credential store held in memory."""
    parse_setup = staticmethod(PC.parse_setup)

    def __init__(self, clip, save_error=None, delete_error=None):
        self.clip, self.saved, self.deleted = clip, None, 0
        self.save_error, self.delete_error = save_error, delete_error

    def clipboard_read(self):
        return self.clip

    def clipboard_clear(self):
        self.clip = ""

    def store_save(self, conn):
        if self.save_error:
            raise self.save_error
        self.saved = dict(conn)

    def store_delete(self):
        if self.delete_error:
            raise self.delete_error
        self.deleted += 1
        self.saved = None
        return True


class ConnectPlatform:
    PlatformError = Platform.PlatformError

    def __init__(self, rows=None, error=None):
        self.rows, self.error, self.envs = rows if rows is not None else [["JOB-1001", "2026-11-20"], ["JOB-1002", "2026-12-01 09:00"]], error, []

    def table(self, env=None):
        self.envs.append(env)
        if self.error:
            raise self.error
        return ["Job ID", "Date Found"], self.rows


def run_connect(d, clip, platform_stub=None, *args, env=None, conn=None):
    conn, plat = conn or Connect(clip), platform_stub or ConnectPlatform()
    saved = S.CONNECT, S.PLATFORM
    S.CONNECT, S.PLATFORM = conn, plat
    old = {k: os.environ.pop(k, None) for k in ("PLATFORM_URL", "PLATFORM_CLIENT_ID", "PLATFORM_CLIENT_SECRET")}
    os.environ.update(env or {})
    try:
        rc, out = run(d, *args)
    finally:
        S.CONNECT, S.PLATFORM = saved
        for k in old:
            os.environ.pop(k, None)
            if old[k] is not None:
                os.environ[k] = old[k]
    return rc, out, conn, plat


def files(d):
    return sorted(os.listdir(d))


def test_connect_happy():
    with tempfile.TemporaryDirectory() as d:
        rc, out, conn, plat = run_connect(d, setup_text(), None, "--connect")
        check("connect: exit 0 and CONNECTED line", rc == 0 and "CONNECTED: as alex (2 jobs, newest found 2026-12-01)" in out, out)
        check("connect: saved to the store", conn.saved and conn.saved["client_secret"] == SECRET and conn.saved["candidate"] == "alex", conn.saved)
        check("connect: clipboard cleared", conn.clip == "")
        check("connect: platform.json", json.load(open(os.path.join(d, "platform.json"))) == {"tracker_backend": "db", "portal_url": "https://tracker.example.com"})
        check("connect: tracker_path.txt", open(os.path.join(d, "tracker_path.txt")).read().strip() == "platform")
        check("connect: test call used the parsed settings, before saving", plat.envs and plat.envs[0]["PLATFORM_CLIENT_SECRET"] == SECRET and plat.envs[0]["PLATFORM_KEY"] == KEY, plat.envs)
        check("connect: no NOTE without env", "NOTE" not in out, out)


def test_connect_other_clipboard_untouched():
    with tempfile.TemporaryDirectory() as d:
        rc, out, conn, plat = run_connect(d, "just some text I copied", None, "--connect")
        check("other clipboard: REFUSED, exit 2", rc == 2 and out.startswith("REFUSED: "), out)
        check("other clipboard: unchanged", conn.clip == "just some text I copied")
        check("other clipboard: no files, nothing saved or sent", files(d) == [] and conn.saved is None and not plat.envs, files(d))


def test_connect_old_setup_refused():
    with tempfile.TemporaryDirectory() as d:
        err = Platform.PlatformError("NO_KEY: this key is not valid.")
        rc, out, conn, plat = run_connect(d, setup_text(), ConnectPlatform(error=err), "--connect")
        check("old setup: REFUSED quoting the platform", rc == 2 and "REFUSED: " in out and "NO_KEY: this key is not valid." in out
              and "Click Connect my tools again, then say done." in out, out)
        check("old setup: nothing saved, no files, clipboard cleared", conn.saved is None and files(d) == [] and conn.clip == "")


def test_connect_guard_changed_workbook():
    with tempfile.TemporaryDirectory() as d:
        book = os.path.join(d, "Master Job Tracker - Mine.xlsx")
        open(book, "wb").write(b"original")
        open(os.path.join(d, "tracker_path.txt"), "w").write(book + "\n")
        sha = hashlib.sha256(b"original").hexdigest()
        rc, out, conn, plat = run_connect(d, setup_text(sha), None, "--connect")
        check("guard: same hash connects", rc == 0 and "CONNECTED" in out, out)
    with tempfile.TemporaryDirectory() as d:
        book = os.path.join(d, "Master Job Tracker - Mine.xlsx")
        open(book, "wb").write(b"edited later")
        open(os.path.join(d, "tracker_path.txt"), "w").write(book + "\n")
        rc, out, conn, plat = run_connect(d, setup_text(hashlib.sha256(b"original").hexdigest()), None, "--connect")
        check("guard: different hash REFUSED with the plain text", rc == 2 and "REFUSED: Your Excel tracker changed after the move. Ask the owner to import "
              "it again (before you connect), then type /connect again." in out, out)
        check("guard: nothing sent or saved, clipboard cleared", not plat.envs and conn.saved is None and conn.clip == "" and "platform.json" not in files(d))


def test_connect_guard_skipped_for_new():
    with tempfile.TemporaryDirectory() as d:
        book = os.path.join(d, "Master Job Tracker - Mine.xlsx")
        open(book, "wb").write(b"anything")
        open(os.path.join(d, "tracker_path.txt"), "w").write(book + "\n")
        rc, out, conn, plat = run_connect(d, setup_text(None), None, "--connect")
        check("no hash: guard skipped", rc == 0 and "CONNECTED" in out, out)


def test_connect_note_when_env_set():
    with tempfile.TemporaryDirectory() as d:
        env = {"PLATFORM_URL": "https://old.example.com", "PLATFORM_CLIENT_ID": "x", "PLATFORM_CLIENT_SECRET": "y"}
        rc, out, conn, plat = run_connect(d, setup_text(), None, "--connect", env=env)
        check("env set: CONNECTED then the NOTE", rc == 0 and "CONNECTED" in out and
              "NOTE: Your older PLATFORM_* settings are no longer used (this connection replaces them); you can remove them." in out, out)
        check("env set: the test call still used the new settings", plat.envs[0]["PLATFORM_URL"] == "https://tracker.example.com", plat.envs)


def test_connect_refused_clipboard_rules():
    with tempfile.TemporaryDirectory() as d:  # lost-edits refusal: the clipboard holds a live key, so it is cleared
        book = os.path.join(d, "t.xlsx")
        open(book, "wb").write(b"edited")
        open(os.path.join(d, "tracker_path.txt"), "w").write(book + "\n")
        rc, out, conn, plat = run_connect(d, setup_text("0" * 64), None, "--connect")
        check("lost-edits refusal clears the clipboard", rc == 2 and "changed after the move" in out and conn.clip == "", (rc, out, conn.clip))


class FailMidWrite:
    """open() stand-in: writing the named file truncates it, then fails."""
    def __init__(self, name):
        self.name, self.real = name, open

    def __call__(self, path, mode="r", *a, **k):
        f = self.real(path, mode, *a, **k)
        if os.path.basename(str(path)) == self.name and mode == "w":
            class Bad:
                def __enter__(s): return s
                def __exit__(s, *x): f.close()
                def write(s, text): raise OSError("disk full")
            return Bad()
        return f


def test_connect_truncating_write_failure_restores():
    import builtins
    with tempfile.TemporaryDirectory() as d:
        target = os.path.join(d, "platform.json")
        open(target, "wb").write(b'{"old": true}')
        real = builtins.open
        builtins.open = FailMidWrite("platform.json")
        try:
            rc, out, conn, plat = run_connect(d, setup_text(), None, "--connect")
        finally:
            builtins.open = real
        check("mid-write failure: REFUSED, old bytes restored", rc == 2 and open(target, "rb").read() == b'{"old": true}', (rc, out))


def test_connect_never_prints_secret():
    with tempfile.TemporaryDirectory() as d:
        outs = [run_connect(d, setup_text(), None, "--connect")[1]]
        outs.append(run_connect(d, setup_text(), ConnectPlatform(error=Platform.PlatformError("NO_KEY")), "--connect")[1])
        outs.append(run_connect(d, "junk", None, "--connect")[1])
        env = {"PLATFORM_URL": "https://old.example.com", "PLATFORM_CLIENT_ID": "x", "PLATFORM_CLIENT_SECRET": "y"}
        outs.append(run_connect(d, setup_text(), None, "--connect", env=env)[1])
    with tempfile.TemporaryDirectory() as d:
        book = os.path.join(d, "Master Job Tracker - Mine.xlsx")
        open(book, "wb").write(b"edited")
        open(os.path.join(d, "tracker_path.txt"), "w").write(book + "\n")
        outs.append(run_connect(d, setup_text(hashlib.sha256(b"x").hexdigest()), None, "--connect")[1])
    with tempfile.TemporaryDirectory() as d:
        for o in outs:
            check("no secret or key in output", SECRET not in o and KEY not in o and PC.PREFIX not in o, o)


def test_connect_save_failure_leaves_nothing():
    with tempfile.TemporaryDirectory() as d:
        c = Connect(setup_text(), save_error=OSError("no"))
        rc, out, conn, plat = run_connect(d, None, None, "--connect", conn=c)
        check("save failure: REFUSED exit 2, nothing written, clipboard cleared", rc == 2 and out.startswith("REFUSED: ") and files(d) == []
              and conn.saved is None and conn.clip == "" and SECRET not in out, out)


def test_connect_file_write_failure_undoes():
    for blocked in ("platform.json", "tracker_path.txt"):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(os.path.join(d, blocked))  # a folder where the file should go: writing it fails
            rc, out, conn, plat = run_connect(d, setup_text(), None, "--connect")
            other = "tracker_path.txt" if blocked == "platform.json" else "platform.json"
            check("write failure (%s): REFUSED naming the file, exit 2" % blocked, rc == 2 and out.startswith("REFUSED: ") and blocked in out, out)
            check("write failure (%s): store undone, clipboard cleared, other file not left" % blocked,
                  conn.saved is None and conn.deleted == 1 and conn.clip == "" and not os.path.exists(os.path.join(d, other)), files(d))


def test_disconnect_failure_is_refused():
    with tempfile.TemporaryDirectory() as d:
        c = Connect("", delete_error=OSError("locked"))
        rc, out, conn, plat = run_connect(d, None, None, "--disconnect", conn=c)
        check("disconnect failure: REFUSED, exit 2, no DISCONNECTED", rc == 2 and out.startswith("REFUSED: ") and "DISCONNECTED" not in out, out)


def test_disconnect():
    with tempfile.TemporaryDirectory() as d:
        open(os.path.join(d, "platform.json"), "w").write('{"tracker_backend": "db"}')
        rc, out, conn, plat = run_connect(d, "", None, "--disconnect")
        check("disconnect: DISCONNECTED, store deleted", rc == 0 and out.strip() == "DISCONNECTED" and conn.deleted == 1, out)
        check("disconnect: platform.json left alone", open(os.path.join(d, "platform.json")).read() == '{"tracker_backend": "db"}')


def test_connect_guard_needs_the_workbook():
    NF = "REFUSED: Your Excel tracker could not be found (is Google Drive running?). Nothing was switched. Tell me where your tracker is, then I will try again."
    sha = hashlib.sha256(b"original").hexdigest()
    with tempfile.TemporaryDirectory() as d:  # no tracker_path.txt (fresh ZIP)
        rc, out, conn, plat = run_connect(d, setup_text(sha), None, "--connect")
        check("no tracker_path.txt: REFUSED, nothing written or saved, clipboard kept",
              rc == 2 and NF in out and not plat.envs and conn.saved is None and conn.clip != "" and files(d) == [], (rc, out, files(d)))
    with tempfile.TemporaryDirectory() as d:  # path missing
        open(os.path.join(d, "tracker_path.txt"), "w").write(os.path.join(d, "gone.xlsx") + chr(10))
        rc, out, conn, plat = run_connect(d, setup_text(sha), None, "--connect")
        check("path missing: REFUSED, clipboard kept", rc == 2 and NF in out and conn.saved is None and conn.clip != "" and "platform.json" not in files(d), out)
    with tempfile.TemporaryDirectory() as d:  # --tracker with a matching workbook
        book = os.path.join(d, "Mine.xlsx")
        open(book, "wb").write(b"original")
        rc, out, conn, plat = run_connect(d, setup_text(sha), None, "--connect", "--tracker", book)
        check("--tracker matching: CONNECTED", rc == 0 and "CONNECTED" in out, out)
    with tempfile.TemporaryDirectory() as d:  # --tracker with a changed workbook
        book = os.path.join(d, "Mine.xlsx")
        open(book, "wb").write(b"edited later")
        rc, out, conn, plat = run_connect(d, setup_text(sha), None, "--connect", "--tracker", book)
        check("--tracker changed: lost-edits refusal, clipboard cleared", rc == 2 and "changed after the move" in out and conn.clip == "" and conn.saved is None, out)
    with tempfile.TemporaryDirectory() as d:  # already connected before
        open(os.path.join(d, "tracker_path.txt"), "w").write("platform" + chr(10))
        rc, out, conn, plat = run_connect(d, setup_text(sha), None, "--connect")
        check("saved path platform: guard skipped", rc == 0 and "CONNECTED" in out, out)
    with tempfile.TemporaryDirectory() as d:  # refusal after the test call clears the clipboard
        rc, out, conn, plat = run_connect(d, setup_text(), ConnectPlatform(error=Platform.PlatformError("NO_KEY")), "--connect")
        check("test-call refusal clears the clipboard", rc == 2 and conn.clip == "", (rc, out))


def test_connect_skill_text():
    skill = os.path.join(FOLDER, ".claude", "skills", "connect", "SKILL.md")
    check("connect skill exists", os.path.isfile(skill))
    if not os.path.isfile(skill):
        return
    t = open(skill, encoding="utf-8").read()
    check("skill has a description", re.search(r"^description: \S.{10,}", t, re.M) is not None)
    check("asks for the portal address from the welcome message", "welcome message" in t and "address" in t)
    check("runs setup_check --connect", "python Tools/setup_check.py --connect" in t and "python3" in t)
    check("never asks to paste into the chat", re.search(r"never (ask me to )?paste", t, re.I) is not None
          and "Ctrl+V" not in t and "paste it here" not in t.lower())
    check("runs Dice doctor when ../dice-auto-apply exists", "../dice-auto-apply" in t and "dice_apply.py doctor" in t)
    check("offers to remove PLATFORM_* variables on a yes", "NOTE:" in t and "PLATFORM_URL" in t and "PLATFORM_KEY" in t
          and re.search(r"[^a-z]yes[^a-z]", t, re.I) is not None)
    check("git clone detected by a command, and a failed pull stops", "rev-parse --is-inside-work-tree" in t and re.search(r"git pull. fails, STOP", t) is not None)
    check("each REFUSED reason has its own handling", all(x in t for x in ("Your Excel tracker changed", "could not be found", "Click Connect my tools again, then say done.",
          "does not hold your setup text", "not supported on this system", "Anything else")))
    check("old settings are tidy-up, no restart", "no longer used" in t and "quit Claude Desktop" not in t and "wins" not in t)
    check("restart advice dropped; /setup carry-on kept", "say the setup line again" in t)
    check("clipboard-not-setup branch is bounded to twice", re.search(r"does not hold your setup text.{0,300}At most twice", t, re.S) is not None)
    check("could-not-be-found: asks for the path, retries with --tracker, at most twice",
          re.search(r"could not be found.{0,700}--tracker.{0,500}At most twice", t, re.S) is not None and "Google Drive" in t)
    check("names the portal button", "Connect my tools" in t)
    check("no hosting name or web address", not re.search(r"https?://|onrender|render\.com|\.com/", t, re.I), t)
    setup = open(os.path.join(FOLDER, "0 - Setup.txt"), encoding="utf-8").read()
    m5 = re.search(r"^5\. .*?(?=^6\. )", setup, re.S | re.M)
    m7 = re.search(r"^7\. .*?(?=^8\. )", setup, re.S | re.M)
    check("setup step 5 names /connect and runs it within setup", bool(m5) and "/connect" in m5.group(0) and "right here" in m5.group(0))
    m8 = re.search(r"^8\. .*?(?=^RULES)", setup, re.S | re.M)
    check("setup step 8: platform candidates skip Drive/sharing and open the portal", bool(m8) and "apply only to an Excel tracker" in m8.group(0)
          and "portal address" in m8.group(0))
    check("setup step 7 says jobs arrive by the feed", bool(m7) and "feed" in m7.group(0).lower() and "/connect" in m7.group(0))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
