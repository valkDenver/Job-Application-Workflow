"""Database mode on the candidate's computer (migration Phase 3): the switch, the settings, and sending a tracker command to the
candidate platform, which runs it on the candidate's own tracker there.

The switch is the file platform.json in the application-workflow folder (never in git):
    {"tracker_backend": "db"}        database mode; anything else, or no file, is Excel mode (the default, today's behaviour)

The settings are user environment variables (never in a file):
    PLATFORM_URL             the platform's address, https://...
    PLATFORM_CLIENT_ID       the tools' sign-in token id and secret, given by the owner
    PLATFORM_CLIENT_SECRET
    PLATFORM_KEY             your personal key: in the portal, "Get a key for my tools"

Python's standard library only, so database mode installs nothing. Nothing is ever retried by itself: a change whose answer was lost
is reported as unknown, to be checked with get.
"""
import gzip, json, os, socket, urllib.error, urllib.request

APP_FOLDER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SWITCH = "platform.json"
TIMEOUT, DICE_TIMEOUT = 60, 300
WRITES = {"set", "edit", "call", "skip", "reopen", "add-columns", "prune-excluded", "extend-ranges", "dice"}
NO_KEY_HINT = "Get a key for your tools in the portal (Get a key for my tools) and put it in PLATFORM_KEY."


class PlatformError(Exception):
    """A plain message for one REFUSED: line."""


def backend(folder=APP_FOLDER):
    """ "db" only when platform.json says exactly {"tracker_backend": "db"}; otherwise "excel"."""
    try:
        with open(os.path.join(folder, SWITCH), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return "excel"
    return "db" if isinstance(data, dict) and data.get("tracker_backend") == "db" else "excel"


def settings(env=None):
    """(url, client id, client secret, personal key or ""); PlatformError naming what is missing (never a value)."""
    env = os.environ if env is None else env
    missing = [k for k in ("PLATFORM_URL", "PLATFORM_CLIENT_ID", "PLATFORM_CLIENT_SECRET") if not str(env.get(k) or "").strip()]
    if missing:
        raise PlatformError("Database mode needs these user environment variables: " + ", ".join(missing) +
                            " (ask the owner). Nothing was changed.")
    url = env["PLATFORM_URL"].strip().rstrip("/")
    if not url.startswith("https://"):
        raise PlatformError("PLATFORM_URL must start with https://. Nothing was changed.")
    return url, env["PLATFORM_CLIENT_ID"].strip(), env["PLATFORM_CLIENT_SECRET"].strip(), str(env.get("PLATFORM_KEY") or "").strip()


def _unknown(write):
    if write:
        return "The platform did not answer in time; the change may or may not be saved. Check with get before repeating it."
    return "The platform did not answer in time. Nothing was changed; try again in a minute."


def send(path, body, opener=None, env=None, timeout=TIMEOUT, write=False):
    """POST body as JSON to the platform's path; the answer as a dict, or PlatformError with a plain message."""
    url, cid, secret, key = settings(env)
    headers = {"Content-Type": "application/json", "CF-Access-Client-Id": cid, "CF-Access-Client-Secret": secret,
               "User-Agent": "tracker-tools", "Accept-Encoding": "gzip"}
    if key:
        headers["X-Tool-Key"] = key
    req = urllib.request.Request(url + path, data=json.dumps(body).encode("utf-8"), method="POST", headers=headers)
    opener = opener or urllib.request.urlopen
    try:
        with opener(req, timeout=timeout) as r:
            status, ctype, data = r.status, r.headers.get("Content-Type", ""), r.read()
            if r.headers.get("Content-Encoding", "") == "gzip":
                data = gzip.decompress(data)
    except urllib.error.HTTPError as e:
        status, ctype, data = e.code, (e.headers.get("Content-Type", "") if e.headers else ""), e.read()
    except (socket.timeout, TimeoutError):
        raise PlatformError(_unknown(write)) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise PlatformError(_unknown(write)) from None
        raise PlatformError(f"The platform could not be reached ({type(e.reason).__name__}). Nothing was changed; try again when "
                            "you are online.") from None
    if ctype.startswith("text/html"):  # Cloudflare's own page, not the platform's answer
        if status in (401, 403) or 200 <= status < 300:
            raise PlatformError("The platform did not accept your sign-in (PLATFORM_CLIENT_ID / PLATFORM_CLIENT_SECRET); ask the "
                                "owner. Nothing was changed.")
        if status == 524:
            raise PlatformError(_unknown(write))
        raise PlatformError(f"The platform is restarting or down ({status}). Nothing was changed; try again in a few minutes.")
    try:
        obj = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise PlatformError(f"The platform's answer ({status}) could not be read. " +
                            ("Check with get before repeating it." if write else "Nothing was changed.")) from None
    if status != 200 or not isinstance(obj, dict):
        why = obj.get("error") if isinstance(obj, dict) else None
        raise PlatformError(str(why or f"The platform refused the request ({status}).") + ("" if "changed" in str(why or "") else
                                                                                           " Nothing was changed."))
    return obj


def run(argv, opener=None, env=None):
    """tracker_tool <command> <tracker> <args> on the platform: (exit code, printed text). The tracker path is never sent: the platform
    always uses the signed-in candidate's own tracker."""
    command = argv[0]
    obj = send("/api/run", {"command": command, "args": list(argv[2:])}, opener, env, write=command in WRITES)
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
