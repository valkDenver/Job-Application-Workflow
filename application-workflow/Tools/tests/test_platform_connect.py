"""Tests for platform_connect.py (onboarding): the setup text, the credential store and the clipboard, with stand-ins only.
The real clipboard and credential store are never touched, except the opt-in Windows check
(CANDIDATE_PLATFORM_REAL_STORE_TEST=1 on Windows, by hand).

  python Tools/tests/test_platform_connect.py      prints "all tests passed"
"""
import base64, json, os, sys

os.environ["TRACKER_BACKEND"] = "excel"
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import platform_client as C
import platform_connect as P

FAIL = []
CONN = {"url": "https://portal.example.com", "client_id": "id-for-tests.access", "client_secret": "secret-for-tests-123",
        "key": "key-for-tests-456", "candidate": "Test Candidate", "imported_sha256": None}
ENV = {"PLATFORM_URL": "https://env.example.com", "PLATFORM_CLIENT_ID": "env-id", "PLATFORM_CLIENT_SECRET": "env-secret",
       "PLATFORM_KEY": "env-key"}


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


def setup_text(d, version="1"):
    raw = base64.urlsafe_b64encode(json.dumps(d).encode("utf-8")).decode("ascii").rstrip("=")
    return f"candidate-platform-setup:{version}:{raw}"


class StandIn:
    def __init__(self, data=None):
        self.data = data

    def save(self, conn):
        self.data = dict(conn)

    def load(self):
        return self.data

    def delete(self):
        had = self.data is not None
        self.data = None
        return had


class Runner:
    def __init__(self, code=0, out=""):
        self.calls, self.code, self.out = [], code, out

    def __call__(self, argv, **kw):
        self.calls.append(list(argv))
        return type("R", (), {"returncode": self.code, "stdout": self.out, "stderr": "boom " + " ".join(argv)})()


def raises(fn, text):
    try:
        fn()
    except ValueError as e:
        return text in str(e)
    except Exception:
        return False
    return False


def test_parse_setup_roundtrip():
    check("roundtrip", P.parse_setup(setup_text(CONN)) == CONN)
    check("sha string", P.parse_setup(setup_text(dict(CONN, imported_sha256="ab" * 32)))["imported_sha256"] == "ab" * 32)
    check("surrounding whitespace", P.parse_setup("  " + setup_text(CONN) + "\r\n") == CONN)


def test_parse_rejects_other_text():
    for bad in ("", "https://portal.example.com", setup_text(CONN, "2"), "candidate-platform-setup:1:!!!notbase64",
                "candidate-platform-setup:1:" + base64.urlsafe_b64encode(b"[1]").decode(),
                setup_text({"url": "x"}), None):
        check("rejects " + repr(bad)[:30], raises(lambda: P.parse_setup(bad), "not a setup"))


def test_store_stand_in_roundtrip():
    P.STORE = StandIn()
    try:
        check("empty", P.store_load() is None and P.store_delete() is False)
        P.store_save(CONN)
        check("load", P.store_load() == CONN)
        check("delete", P.store_delete() is True and P.store_load() is None)
    finally:
        P.STORE = None


def test_settings_store_wins_over_env():
    P.STORE = StandIn(CONN)
    try:
        check("store wins", C.settings(ENV, store=P.store_load) == (CONN["url"], CONN["client_id"], CONN["client_secret"], CONN["key"]))
    finally:
        P.STORE = None
    P.STORE = StandIn()
    try:
        check("env used when nothing is stored", C.settings(ENV, store=P.store_load) == ("https://env.example.com", "env-id", "env-secret", "env-key"))
    finally:
        P.STORE = None


def test_settings_store_when_no_env():
    P.STORE = StandIn(CONN)
    try:
        check("store", C.settings({}, store=P.store_load) == (CONN["url"], CONN["client_id"], CONN["client_secret"], CONN["key"]))
    finally:
        P.STORE = None


def test_settings_neither_names_connect():
    P.STORE = StandIn()
    try:
        try:
            C.settings({}, store=P.store_load)
            check("neither raises", False)
        except C.PlatformError as e:
            check("neither names /connect (not connected, no PLATFORM_* names)", "/connect" in str(e) and "not connected" in str(e)
                  and "PLATFORM_URL" not in str(e), e)
    finally:
        P.STORE = None


def test_mac_commands():
    r = Runner()
    P.store_save(CONN, system="darwin", runner=r)
    argv = r.calls[0]
    check("add", argv[:2] == ["security", "add-generic-password"] and "-U" in argv and argv[argv.index("-s") + 1] == "candidate-platform"
          and argv[argv.index("-a") + 1] == "tools", argv)
    check("secret only via -w", json.loads(argv[argv.index("-w") + 1]) == CONN and sum(CONN["client_secret"] in a for a in argv) == 1)
    r = Runner(out=json.dumps(CONN) + "\n")
    check("load", P.store_load(system="darwin", runner=r) == CONN and r.calls[0][:2] == ["security", "find-generic-password"]
          and r.calls[0][-1] == "-w", r.calls)
    check("load missing", P.store_load(system="darwin", runner=Runner(code=44)) is None)
    r = Runner()
    check("delete", P.store_delete(system="darwin", runner=r) is True and r.calls[0][:2] == ["security", "delete-generic-password"])
    check("delete missing", P.store_delete(system="darwin", runner=Runner(code=44)) is False)
    try:
        P.store_save(CONN, system="darwin", runner=Runner(code=1))
        check("save failure raises", False)
    except Exception as e:
        check("error holds no secret", CONN["client_secret"] not in str(e) and CONN["key"] not in str(e), e)
    r = Runner(out="pasted")
    check("pbpaste", P.clipboard_read("darwin", r) == "pasted" and r.calls[0] == ["pbpaste"])
    r = Runner()
    P.clipboard_clear("darwin", r)
    check("pbcopy", r.calls[0] == ["pbcopy"])


def test_linux_not_supported():
    for fn in (lambda: P.store_save(CONN, system="linux"), lambda: P.store_load(system="linux"),
               lambda: P.store_delete(system="linux"), lambda: P.clipboard_read("linux", None),
               lambda: P.clipboard_clear("linux", None)):
        check("linux refuses", raises(fn, "not supported"))


def test_real_windows_store():
    if sys.platform != "win32" or os.environ.get("CANDIDATE_PLATFORM_REAL_STORE_TEST") != "1":
        return
    saved = P.store_load()
    try:
        P.store_save(CONN)
        check("real roundtrip", P.store_load() == CONN)
        check("real delete", P.store_delete() is True and P.store_load() is None)
    finally:
        P.store_delete()
        if saved:
            P.store_save(saved)


for name, fn in list(globals().items()):
    if name.startswith("test_"):
        fn()
if FAIL:
    print("FAILED:\n  " + "\n  ".join(FAIL))
    sys.exit(1)
print("all tests passed")
