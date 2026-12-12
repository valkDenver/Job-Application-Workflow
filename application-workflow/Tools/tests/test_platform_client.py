"""Tests for platform_client.py (migration Phase 3): the database-mode switch, the settings, and sending a command to the platform.
Offline: every request goes to a fake opener. No real address, token or key is used.

  python Tools/tests/test_platform_client.py      prints "all tests passed"
"""
import io, json, os, socket, sys, tempfile, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import platform_client as C

FAIL = []
ENV = {"PLATFORM_URL": "https://portal.example.com", "PLATFORM_CLIENT_ID": "id-for-tests.access",
       "PLATFORM_CLIENT_SECRET": "secret-for-tests-123", "PLATFORM_KEY": "key-for-tests-456"}
SECRETS = ("secret-for-tests-123", "key-for-tests-456")


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


class Answer(io.BytesIO):
    def __init__(self, body, status=200, ctype="application/json"):
        super().__init__(body if isinstance(body, bytes) else json.dumps(body).encode("utf-8"))
        self.status, self.headers = status, {"Content-Type": ctype}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(status, body, ctype):
    return urllib.error.HTTPError("https://portal.example.com/x", status, "x", {"Content-Type": ctype}, io.BytesIO(body))


def refused(fn):
    try:
        fn()
    except C.PlatformError as e:
        return str(e)
    return None


def test_backend():
    """Portal only: "db" for exactly {"tracker_backend": "db"}; anything else is "none" (not connected), never Excel. Only
    TRACKER_BACKEND=excel (tests, the owner's tools, the service's init child) gives "excel"."""
    saved = os.environ.pop("TRACKER_BACKEND", None)
    try:
        with tempfile.TemporaryDirectory() as d:
            check("no switch file: none", C.backend(d) == "none", C.backend(d))
            p = os.path.join(d, "platform.json")
            for content, want in (("", "none"), ("{not json", "none"), ('{"tracker_backend": "x"}', "none"), ('["db"]', "none"),
                                  ('{"tracker_backend": "DB"}', "none"), ('{"tracker_backend": "excel"}', "none"),
                                  ('{"tracker_backend": "db"}', "db")):
                with open(p, "w", encoding="utf-8") as f:
                    f.write(content)
                check(f"switch {content!r}", C.backend(d) == want, C.backend(d))
            os.environ["TRACKER_BACKEND"] = "excel"
            check("TRACKER_BACKEND=excel wins over the file", C.backend(d) == "excel")
            os.remove(p)
            check("TRACKER_BACKEND=excel with no file", C.backend(d) == "excel")
    finally:
        os.environ.pop("TRACKER_BACKEND", None)
        if saved is not None:
            os.environ["TRACKER_BACKEND"] = saved
    check("the not-connected line", C.NOT_CONNECTED == "Your tools are not connected to your portal. Type /connect (the portal "
                                                       "address is in your welcome message).", C.NOT_CONNECTED)


def test_settings():
    check("all set", C.settings(ENV) == ("https://portal.example.com", "id-for-tests.access", "secret-for-tests-123", "key-for-tests-456"))
    check("the key is optional", C.settings({k: v for k, v in ENV.items() if k != "PLATFORM_KEY"})[3] == "")
    why = refused(lambda: C.settings({k: v for k, v in ENV.items() if k not in ("PLATFORM_URL", "PLATFORM_CLIENT_SECRET")}))
    check("missing settings are named", why and "PLATFORM_URL" in why and "PLATFORM_CLIENT_SECRET" in why, why)
    why = refused(lambda: C.settings(dict(ENV, PLATFORM_URL="http://portal.example.com")))
    check("http is refused", why and "https://" in why, why)
    check("a trailing slash is dropped", C.settings(dict(ENV, PLATFORM_URL="https://portal.example.com/"))[0] == "https://portal.example.com")


def test_run_sends():
    sent = []

    def opener(req, timeout=None):
        sent.append((req, timeout))
        return Answer({"exit": 0, "output": "== JOB-1003\nCompany: Client 1003 Inc\n"})
    rc, text = C.run(["get", r"C:\Users\x\Master Job Tracker - X.xlsx", "JOB-1003"], opener=opener, env=ENV)
    check("the server's answer comes back as it is", (rc, text) == (0, "== JOB-1003\nCompany: Client 1003 Inc\n"), (rc, text))
    req, timeout = sent[0]
    body = json.loads(req.data)
    check("POST to /api/run", req.full_url == "https://portal.example.com/api/run" and req.get_method() == "POST", req.full_url)
    check("the tracker path is never sent", body == {"command": "get", "args": ["JOB-1003"]}, body)
    check("JSON content type", req.get_header("Content-type") == "application/json", req.headers)
    check("the shared token and the personal key", req.get_header("Cf-access-client-id") == "id-for-tests.access"
          and req.get_header("Cf-access-client-secret") == "secret-for-tests-123" and req.get_header("X-tool-key") == "key-for-tests-456",
          req.headers)
    check("a timeout is set", timeout == 60, timeout)
    sent.clear()
    C.run(["summary", "x"], opener=opener, env={k: v for k, v in ENV.items() if k != "PLATFORM_KEY"})
    check("no key set: no key header", sent[0][0].get_header("X-tool-key") is None, sent[0][0].headers)


def test_table_and_dice():
    sent = []

    def opener(req, timeout=None):
        sent.append((req, timeout))
        if req.full_url.endswith("/api/tracker"):
            return Answer({"name": "T", "columns": ["Job ID", "Company"], "loaded_at": 1.0, "stamp": 1.0,
                           "rows": [["JOB-1001", "A"], ["JOB-1002", None]], "t": [5.0, 6.0]})
        return Answer({"done": ["a"], "dropped": [], "report": []})
    check("table: columns and rows in column order", C.table(opener=opener, env=ENV) == (["Job ID", "Company"], [["JOB-1001", "A"], ["JOB-1002", ""]]))
    got = C.dice([{"id": "a", "job": "JOB-1001", "kind": "applied"}], opener=opener, env=ENV)
    check("dice: the server's answer", got == {"done": ["a"], "dropped": [], "report": []}, got)
    mine = []
    check("me: posted to /api/me", C.me(opener=lambda req, timeout=None: mine.append(req) or Answer({"candidate": "alex", "name": "A"}), env=ENV)
          == {"candidate": "alex", "name": "A"} and mine[-1].full_url.endswith("/api/me"), mine)
    check("dice: posted to /api/dice with a longer timeout", sent[-1][0].full_url.endswith("/api/dice") and sent[-1][1] == 300, sent[-1])


def test_gzipped_answer():
    import gzip
    sent = []

    def opener(req, timeout=None):
        sent.append(req)
        a = Answer(gzip.compress(json.dumps({"name": "T", "columns": ["Job ID"], "rows": [["JOB-1"]], "t": [1.0]}).encode()))
        a.headers["Content-Encoding"] = "gzip"
        return a
    check("a gzipped answer is unpacked", C.table(opener=opener, env=ENV) == (["Job ID"], [["JOB-1"]]))
    check("the client says it accepts gzip", sent[0].get_header("Accept-encoding") == "gzip", sent[0].headers)


def test_connection_failures_after_sending():
    """Errors that urllib does not wrap (a reset, a cut answer, a broken gzip) are plain messages too; for a write: unknown (review I3)."""
    import http.client
    cases = [("reset on a write", "call", ConnectionResetError(10054, "reset"), "may or may not be saved"),
             ("disconnected on a write", "edit", http.client.RemoteDisconnected("closed"), "may or may not be saved"),
             ("reset on a read", "get", ConnectionResetError(10054, "reset"), "could not be reached")]
    for name, cmd, exc, want in cases:
        def opener(req, timeout=None, exc=exc):
            raise exc
        why = refused(lambda: C.run([cmd, "t", "JOB-1001"], opener=opener, env=ENV))
        check(f"{name}: plain", why is not None and want in why, why)

    class Cut(Answer):
        def read(self, *a):
            raise http.client.IncompleteRead(b"{")
    why = refused(lambda: C.run(["set", "t", "JOB-1"], opener=lambda req, timeout=None: Cut(b""), env=ENV))
    check("a cut answer on a write: unknown", why and "may or may not be saved" in why, why)
    bad = Answer(b"not gzip")
    bad.headers["Content-Encoding"] = "gzip"
    why = refused(lambda: C.run(["get", "t", "JOB-1"], opener=lambda req, timeout=None: bad, env=ENV))
    check("a broken gzip answer: plain", why and "could not be read" in why, why)


def test_server_errors_and_writes():
    why = refused(lambda: C.run(["edit", "t", "JOB-1"], env=ENV, opener=lambda req, timeout=None: (_ for _ in ()).throw(
        http_error(500, b'{"error": "The server hit an unexpected error."}', "application/json"))))
    check("a 500 on a write: check with get, not 'nothing was changed' (review M3)", why and "Check with get" in why and "Nothing was changed" not in why, why)
    why = refused(lambda: C.run(["unsent", "t", "--rotate"], env=ENV, opener=lambda req, timeout=None: (_ for _ in ()).throw(socket.timeout("t"))))
    check("unsent --rotate counts as a write", why and "may or may not be saved" in why, why)


def test_gzipped_error_and_no_redirects():
    import gzip
    err = urllib.error.HTTPError("https://portal.example.com/x", 403, "x", {"Content-Type": "application/json", "Content-Encoding": "gzip"},
                                 io.BytesIO(gzip.compress(json.dumps({"error": "Get a key for your tools in the portal (Get a key for my tools) and put it in PLATFORM_KEY."}).encode())))
    why = refused(lambda: C.run(["get", "t", "JOB-1"], env=ENV, opener=lambda req, timeout=None: (_ for _ in ()).throw(err)))
    check("a gzipped error answer is unpacked (review M4)", why and "PLATFORM_KEY" in why, why)
    redirect = http_error(302, b"", "text/plain")
    why = refused(lambda: C.run(["get", "t", "JOB-1"], env=ENV, opener=lambda req, timeout=None: (_ for _ in ()).throw(redirect)))
    check("a redirect is not followed: the sign-in was not accepted (review M5)", why and "did not accept your sign-in" in why, why)
    check("the default opener follows no redirects", C.OPENER is not None and not any(
        type(h).__name__ == "HTTPRedirectHandler" for h in C.OPENER.handlers), [type(h).__name__ for h in C.OPENER.handlers])


def test_odd_characters_in_settings():
    """A stray character in a pasted secret or key is a plain message, not a traceback (pre-merge review F7)."""
    for k, v in (("PLATFORM_CLIENT_SECRET", "secret" + chr(10) + "more"), ("PLATFORM_KEY", "k" + chr(0x2019) + "ey")):
        why = refused(lambda: C.run(["get", "t", "JOB-1"], env=dict(ENV, **{k: v}),
                                    opener=lambda req, timeout=None: Answer({"exit": 0, "output": ""})))
        check(f"{k} with an odd character: a plain message", why is not None and "settings" in why and v not in why, why)


def test_no_hosting_names():
    """The public client names no hosting provider (the platform's address and sign-in are the owner's settings)."""
    src = open(C.__file__, encoding="utf-8").read().lower() + open(__file__, encoding="utf-8").read().lower()
    word = "cloud" + "flare"
    check("no provider name in the client or its tests", word not in src)


def test_failures_are_plain():
    cases = [
        ("unreachable", "get", urllib.error.URLError(OSError("no route")), "could not be reached"),
        ("timeout on a read", "summary", socket.timeout("timed out"), "did not answer in time"),
        ("timeout on a write", "set", socket.timeout("timed out"), "may or may not be saved"),
        ("Access refused the token", "get", http_error(403, b"<html>Access</html>", "text/html"), "did not accept your sign-in"),
        ("a 524 timeout page on a write", "edit", http_error(524, b"<html>524</html>", "text/html"), "may or may not be saved"),
        ("a 524 timeout page on a read", "get", http_error(524, b"<html>524</html>", "text/html"), "did not answer in time"),
        ("platform down", "get", http_error(502, b"<html>502</html>", "text/html"), "restarting or down"),
        ("no personal key", "get", http_error(403, json.dumps({"error": "Get a key for your tools in the portal (Get a key for my tools) and put it in PLATFORM_KEY."}).encode(), "application/json"), "PLATFORM_KEY"),
        ("a refusal of the platform", "get", http_error(415, b'{"error": "Send the body as application/json."}', "application/json"),
         "Send the body as application/json."),
        ("not JSON", "get", Answer(b"garbage", 200, "text/plain"), "could not be read"),
    ]
    for name, cmd, outcome, want in cases:
        def opener(req, timeout=None, outcome=outcome):
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome
        why = refused(lambda: C.run([cmd, "t", "JOB-1001"], opener=opener, env=ENV))
        check(f"{name}: a plain message", why is not None and want in why, why)
        check(f"{name}: no secret in it", why is None or not any(s in why for s in SECRETS), why)
        if cmd in ("get", "summary") and why:
            check(f"{name}: a read says nothing changed", "Nothing was changed" in why or "nothing was changed" in why.lower(), why)


def test_settings_missing_is_plain():
    why = refused(lambda: C.run(["get", "t", "JOB-1"], opener=lambda *a, **k: None, env={}))
    check("no settings: not connected, names /connect", why and "not connected to your portal" in why and "/connect" in why, why)
    check("no settings: no PLATFORM_* names for a candidate", why and "PLATFORM_" not in why and "database mode" not in why.lower(), why)
    conn = {"url": "https://stored.example.com", "client_id": "sid", "client_secret": "ssecret", "key": "skey"}
    check("a stand-in store is used when the env lacks settings", C.settings({}, store=lambda: conn) == ("https://stored.example.com", "sid", "ssecret", "skey"))
    check("the store wins over the environment", C.settings(ENV, store=lambda: conn)[0] == "https://stored.example.com")
    check("the environment is used when nothing is stored", C.settings(ENV, store=lambda: None)[0] == "https://portal.example.com")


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
