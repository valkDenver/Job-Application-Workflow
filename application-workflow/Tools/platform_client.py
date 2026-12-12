"""The candidate's tools and their portal (migration Phase 3; portal only since the Excel retirement, step 1): the switch, the
settings, and sending a tracker command to the candidate platform, which runs it on the candidate's own tracker there.

The switch is the file platform.json in the application-workflow folder (never in git), written by /connect:
    {"tracker_backend": "db"}        connected: the tools work on the portal; anything else, or no file, is "not connected", and
                                     every candidate command refuses with NOT_CONNECTED (there is no Excel mode for candidates)

The settings are the connection kept in the system's credential store by /connect (platform_connect.py), which wins. Only when nothing
is stored are these user environment variables used (the older way, never in a file):
    PLATFORM_URL             the platform's address, https://...
    PLATFORM_CLIENT_ID       the tools' sign-in token id and secret, given by the owner
    PLATFORM_CLIENT_SECRET
    PLATFORM_KEY             your personal key, given by the owner

Python's standard library only, so database mode installs nothing. Nothing is ever retried by itself: a change whose answer was lost
is reported as unknown, to be checked with get.
"""
import gzip, http.client, json, os, socket, urllib.error, urllib.request, zlib

APP_FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SWITCH = "platform.json"
TIMEOUT, DICE_TIMEOUT = 60, 300
WRITES = {"set", "edit", "call", "skip", "reopen", "add-columns", "prune-excluded", "extend-ranges", "dice"}


NOT_CONNECTED = "Your tools are not connected to your portal. Type /connect (the portal address is in your welcome message)."


class PlatformError(Exception):
    """A plain message for one REFUSED: line."""


def backend(folder=APP_FOLDER):
    """ "db" only when platform.json says exactly {"tracker_backend": "db"}; otherwise "none" (not connected: the candidate commands
    refuse with NOT_CONNECTED). Only the environment variable TRACKER_BACKEND=excel gives "excel", whatever the file says: the
    tests, the owner's tools and the service's init child set it, so they work on workbooks and never reach a real platform."""
    if os.environ.get("TRACKER_BACKEND") == "excel":
        return "excel"
    try:
        with open(os.path.join(folder, SWITCH), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return "none"
    return "db" if isinstance(data, dict) and data.get("tracker_backend") == "db" else "none"


def settings(env=None, store=None):
    """(url, client id, client secret, personal key or ""); PlatformError naming what is missing (never a value).
    Order: the connection kept in the system's credential store by /connect (store: a function returning it or None; default
    platform_connect.store_load, used only when env is not given, so a caller passing its own env never reaches the real store);
    else the PLATFORM_* environment variables when all three of URL, ID and SECRET are set; else the error. A stored connection wins
    because /connect issues a new key, which makes the key in older environment variables dead."""
    explicit = env is not None
    env = os.environ if env is None else env
    conn = None
    if store is not None or not explicit:
        try:
            if store is None:
                import platform_connect
                store = platform_connect.store_load
            conn = store()
        except Exception:  # an unsupported system or an unreadable store: fall to the environment variables
            conn = None
    if isinstance(conn, dict) and all(str(conn.get(k) or "").strip() for k in ("url", "client_id", "client_secret")):
        env = {"PLATFORM_URL": conn["url"], "PLATFORM_CLIENT_ID": conn["client_id"], "PLATFORM_CLIENT_SECRET": conn["client_secret"],
               "PLATFORM_KEY": conn.get("key") or ""}
    else:
        missing = [k for k in ("PLATFORM_URL", "PLATFORM_CLIENT_ID", "PLATFORM_CLIENT_SECRET") if not str(env.get(k) or "").strip()]
        if len(missing) == 3:
            raise PlatformError("Your tools are not connected to your portal: type /connect. Nothing was changed.")
        if missing:  # the owner-only route (decision 9): some PLATFORM_* variables set, say which are missing
            raise PlatformError("Your tools' connection is incomplete: " + ", ".join(missing) +
                                " is missing (ask the owner), or type /connect. Nothing was changed.")
    url = env["PLATFORM_URL"].strip().rstrip("/")
    if not url.startswith("https://"):
        raise PlatformError("PLATFORM_URL must start with https://. Nothing was changed.")
    return url, env["PLATFORM_CLIENT_ID"].strip(), env["PLATFORM_CLIENT_SECRET"].strip(), str(env.get("PLATFORM_KEY") or "").strip()


def _unknown(write):
    if write:
        return "The platform did not answer in time; the change may or may not be saved. Check with get before repeating it."
    return "The platform did not answer in time. Nothing was changed; try again in a minute."


def _no_redirects():
    """urllib's opener without redirects: a redirect (for example the sign-in service's login page, or a wrong PLATFORM_URL) would carry the
    secret and the key to another address; it is reported as a refused sign-in instead."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None
    opener = urllib.request.build_opener(NoRedirect)
    opener.handlers[:] = [h for h in opener.handlers if type(h) is not urllib.request.HTTPRedirectHandler]
    return opener


OPENER = _no_redirects()


def _unpack(data, headers):
    if (headers.get("Content-Encoding", "") if headers else "") == "gzip":
        return gzip.decompress(data)
    return data


def send(path, body, opener=None, env=None, timeout=TIMEOUT, write=False):
    """POST body as JSON to the platform's path; the answer as a dict, or PlatformError with a plain message (never a traceback)."""
    url, cid, secret, key = settings(env)
    headers = {"Content-Type": "application/json", "CF-Access-Client-Id": cid, "CF-Access-Client-Secret": secret,
               "User-Agent": "tracker-tools", "Accept-Encoding": "gzip"}
    if key:
        headers["X-Tool-Key"] = key
    req = urllib.request.Request(url + path, data=json.dumps(body).encode("utf-8"), method="POST", headers=headers)
    opener = opener or OPENER.open
    unreadable = f"The platform's answer could not be read. " + ("Check with get before repeating it." if write else "Nothing was changed.")
    try:
        for k, v in headers.items():  # a stray character pasted into a setting: said plainly, never a traceback
            v.encode("latin-1")
            if "\n" in v or "\r" in v:
                raise ValueError(k)
    except (UnicodeEncodeError, ValueError):
        raise PlatformError("A setting holds a character it cannot hold (PLATFORM_CLIENT_ID, PLATFORM_CLIENT_SECRET or PLATFORM_KEY): "
                            "check your settings and type them again. Nothing was changed.") from None
    try:
        try:
            with opener(req, timeout=timeout) as r:
                status, ctype, data = r.status, r.headers.get("Content-Type", ""), _unpack(r.read(), r.headers)
        except urllib.error.HTTPError as e:
            status, ctype, data = e.code, (e.headers.get("Content-Type", "") if e.headers else ""), _unpack(e.read() or b"", e.headers)
    except (socket.timeout, TimeoutError):
        raise PlatformError(_unknown(write)) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise PlatformError(_unknown(write)) from None
        raise PlatformError(f"The platform could not be reached ({type(e.reason).__name__}). Nothing was changed; try again when "
                            "you are online.") from None
    except (gzip.BadGzipFile, EOFError, zlib.error):
        raise PlatformError(unreadable) from None
    except (OSError, http.client.HTTPException) as e:  # a reset or a cut answer after the request went out
        if write:
            raise PlatformError(_unknown(write)) from None
        raise PlatformError(f"The platform could not be reached ({type(e).__name__}). Nothing was changed; try again in a minute.") from None
    if 300 <= status < 400:
        raise PlatformError("The platform did not accept your sign-in (PLATFORM_CLIENT_ID / PLATFORM_CLIENT_SECRET, or PLATFORM_URL); "
                            "ask the owner. Nothing was changed.")
    if ctype.startswith("text/html"):  # the sign-in service's own page, not the platform's answer
        if status in (401, 403) or 200 <= status < 300:
            raise PlatformError("The platform did not accept your sign-in (PLATFORM_CLIENT_ID / PLATFORM_CLIENT_SECRET); ask the "
                                "owner. Nothing was changed.")
        if status == 524 or (write and status >= 500):
            raise PlatformError(_unknown(write))
        raise PlatformError(f"The platform is restarting or down ({status}). Nothing was changed; try again in a few minutes.")
    try:
        obj = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise PlatformError(unreadable) from None
    if status != 200 or not isinstance(obj, dict):
        why = str((obj.get("error") if isinstance(obj, dict) else None) or f"The platform refused the request ({status}).")
        if write and status >= 500:
            raise PlatformError(why + " The change may or may not be saved. Check with get before repeating it.")
        raise PlatformError(why + ("" if "changed" in why else " Nothing was changed."))
    return obj


def run(argv, opener=None, env=None):
    """tracker_tool <command> <tracker> <args> on the platform: (exit code, printed text). The tracker path is never sent: the platform
    always uses the signed-in candidate's own tracker."""
    command = argv[0]
    write = command in WRITES or (command == "unsent" and "--rotate" in argv)
    obj = send("/api/run", {"command": command, "args": list(argv[2:])}, opener, env, write=write)
    if not isinstance(obj.get("exit"), int) or not isinstance(obj.get("output"), str):
        raise PlatformError("The platform's answer could not be read. Check with get before repeating it.")
    return obj["exit"], obj["output"]


def me(opener=None, env=None):
    """Who the platform signs these tools in as: {"candidate", "name"}."""
    return send("/api/me", {}, opener, env)


def table(opener=None, env=None):
    """The Master Tracker on the platform: (columns, rows as lists in column order)."""
    obj = send("/api/tracker", {}, opener, env)
    cols = list(obj.get("columns") or [])
    return cols, [[str(v if v is not None else "") for v in r] for r in obj.get("rows") or []]


def dice(items, opener=None, env=None):
    """Dice's queued results, applied on the platform by Dice's own rules: {"done", "dropped", "report"}."""
    return send("/api/dice", {"items": list(items)}, opener, env, timeout=DICE_TIMEOUT, write=True)
