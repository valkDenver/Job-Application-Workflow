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


def test_not_connected_is_a_fix_and_the_run_carries_on():
    """Portal only: without a connection ("none", and "excel" too, which only tests and the owner's tools set) the tracker line is a
    FIX naming /connect; the other checks still run (/setup runs this before /connect); no workbook, Drive or sharing check."""
    with tempfile.TemporaryDirectory() as d:
        mine = os.path.join(d, "Master Job Tracker - Mine.xlsx")
        clean_copy(TEMPLATE, mine)
        for mode in ("none", "excel"):
            client = Platform(mode)
            rc, out = run_with(d, client)
            check(f"{mode}: a FIX line naming /connect", rc == 1 and "FIX  tracker: not connected to your portal" in out
                  and "/connect" in out and not client.sent, out)
            check(f"{mode}: packages and the profile still checked", "packages" in out and "Candidate Profile" in out, out)
            check(f"{mode}: no Drive, sharing or workbook line", "Google Drive" not in out and "Viewer" not in out
                  and ".xlsx" not in out, out)
            rc, out = run_with(d, client, "--tracker", mine, "--fix")
            check(f"{mode}: --tracker on a plain run is only for /connect", "--tracker is only for /connect" in out
                  and not os.path.exists(os.path.join(d, "tracker_path.txt")), out)
    check("no sharing address in the module", not hasattr(S, "SHARE_WITH") and "@gmail.com" not in open(S.__file__, encoding="utf-8").read())


def test_database_mode_reported():
    with tempfile.TemporaryDirectory() as d:
        ok = Platform("db", {"candidate": "alex", "name": "Alex"})
        rc, out = run_with(d, ok)
        check("connected: the portal answers as the candidate", "tracker: on your portal, as alex" in out and ok.sent == ["me"], out)
        check("connected: no 'database mode' wording", "database mode" not in out.lower(), out)
        down = Platform("db", Platform.PlatformError("The platform could not be reached (x). Nothing was changed; try again when you are online."))
        rc, out = run_with(d, down)
        check("connected: a portal that does not answer is a problem to fix", rc == 1 and "could not be reached" in out, out)
        unset = Platform("db", Platform.PlatformError("Your tools' connection is incomplete: PLATFORM_KEY is missing"))
        rc, out = run_with(d, unset)
        check("connected: the client's reason is shown", rc == 1 and "PLATFORM_KEY" in out, out)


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


def test_profile_checks():
    with tempfile.TemporaryDirectory() as d:
        rc, out = run(d)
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
    check("sends me to the portal from the welcome message, without asking for the address", "welcome message" in t
          and "Do not ask me to type the address" in t and "Ask me for the portal address" not in t)
    check("runs setup_check --connect", "python Tools/setup_check.py --connect" in t and "python3" in t)
    check("never asks to paste into the chat", re.search(r"never (ask me to )?paste", t, re.I) is not None
          and "Ctrl+V" not in t and "paste it here" not in t.lower())
    check("runs Dice doctor when ../dice-auto-apply exists", "../dice-auto-apply" in t and "dice_apply.py doctor" in t)
    check("Dice: one plain line pointing to its own setup, never doctor's details", 'say "set up Dice auto apply"' in t
          and "Do not list doctor's lines" in t and "do not guess why" in t)
    check("offers to remove PLATFORM_* variables on a yes", "NOTE:" in t and "PLATFORM_URL" in t and "PLATFORM_KEY" in t
          and re.search(r"[^a-z]yes[^a-z]", t, re.I) is not None)
    check("no update step: the session start already updates the copy", "git pull" not in t and "UPDATE." not in t)
    check("steps run 1 to 5, and old settings carry on with Dice (step 4)", all(f"{n}. " in t for n in range(1, 6)) and "6. " not in t
          and "carry on with step 4" in t and "4. DICE." in t)
    check("each REFUSED reason has its own handling", all(x in t for x in ("Your Excel tracker changed", "could not be found", "Click Connect my tools again, then say done.",
          "does not hold your setup text", "not supported on this system", "Anything else")))
    check("old settings are tidy-up, no restart", "no longer used" in t and "quit Claude Desktop" not in t and "wins" not in t)
    check("restart advice dropped; inside /setup the setup goes on by itself", "the setup goes on by itself" in t and "say the setup line again" not in t)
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
    check("setup step 8: the portal, no Drive or sharing", bool(m8) and "portal" in m8.group(0) and "Google Drive" not in m8.group(0)
          and "Viewer" not in m8.group(0) and "/get-jobs" not in m8.group(0))
    check("setup step 7: jobs arrive in the portal on their own, nothing to import", bool(m7) and "portal on their own" in m7.group(0)
          and "import-feed" not in m7.group(0))
    check("setup step 5: no Excel branch", bool(m5) and "Excel" not in m5.group(0) and "Google Drive" not in m5.group(0))
    check("connect skill: DISCONNECT, no way back to Excel", "DISCONNECT." in t and "GOING BACK" not in t and "go back to Excel" not in t)


def test_updates_line():
    """The update state (self_update.status_info) is one line of the report; FOLDER decides which clone it reads."""
    sys.path.insert(0, HERE)
    import test_self_update as TU
    with tempfile.TemporaryDirectory() as d:
        rc, out = run(d)
        check("updates: a plain folder is OK, not a git clone", "OK   workflow updates: off (not a git clone; README, Getting updates)\n" in out, out)
    with TU.temp() as tmp:
        _owner, cand = TU.make_repos(tmp)
        d = os.path.join(cand, "application-workflow")
        before = TU.state(cand)
        rc, out = run(d)
        check("updates: a clone on main is on", "OK   workflow updates: on (main, version " in out, out)
        TU.g(cand, "switch", "--quiet", "-c", "release")
        rc, out = run(d)
        line = [ln for ln in out.splitlines() if "workflow updates" in ln]
        check("updates: a clone on another branch is OK, a development copy", len(line) == 1
              and line[0] == "OK   workflow updates: off (branch release: a development copy)" and "/check-setup" not in out.split("workflow updates")[1].splitlines()[0], out)
        TU.g(cand, "switch", "--quiet", "main")
        TU.g(cand, "branch", "--quiet", "-D", "release")
        check("updates: the check changed nothing in the clone", TU.state(cand) == before)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
