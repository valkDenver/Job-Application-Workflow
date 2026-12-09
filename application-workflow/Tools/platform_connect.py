"""Connecting this computer to the candidate platform: the setup text, the system's credential store, and the clipboard.

The setup text is `candidate-platform-setup:1:<base64url of JSON>` with url, client_id, client_secret, key, candidate and
imported_sha256 (a string or null). The connection is kept in the system's credential store (Windows Credential Manager, Mac
Keychain), never in a file. Linux is not supported here (the environment-variable route still works).

Python's standard library only. Nothing here prints or logs a value; errors never carry one.
"""
import base64, binascii, json, subprocess, sys

PREFIX = "candidate-platform-setup:1:"
TARGET, ACCOUNT = "candidate-platform", "tools"
FIELDS = ("url", "client_id", "client_secret", "key", "candidate", "imported_sha256")
STORE = None  # a test hook: an object with save(conn), load(), delete(); when set, every store function uses it


def parse_setup(text):
    """The connection dict from a setup text; ValueError("not a setup") for anything else."""
    try:
        t = text.strip()
        if not t.startswith(PREFIX):
            raise ValueError
        raw = t[len(PREFIX):]
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8"))
        if not isinstance(data, dict) or any(k not in data for k in FIELDS):
            raise ValueError
        if any(not isinstance(data[k], str) for k in FIELDS if k != "imported_sha256"):
            raise ValueError
        if data["imported_sha256"] is not None and not isinstance(data["imported_sha256"], str):
            raise ValueError
        return {k: data[k] for k in FIELDS}
    except (ValueError, AttributeError, binascii.Error, UnicodeError):
        raise ValueError("not a setup") from None


def _kind(system):
    if system == "win32":
        return "win"
    if system == "darwin":
        return "mac"
    raise ValueError("not supported")


# ---- Windows: Credential Manager through ctypes

def _win():
    import ctypes
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

    class CRED(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                    ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
                    ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                    ("UserName", wintypes.LPWSTR)]
    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    adv.CredWriteW.argtypes = [ctypes.POINTER(CRED), wintypes.DWORD]
    adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(CRED))]
    adv.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    adv.CredFree.argtypes = [ctypes.c_void_p]
    return ctypes, CRED, adv


def _win_save(conn):
    ctypes, CRED, adv = _win()
    blob = json.dumps(conn).encode("utf-8")
    buf = (ctypes.c_ubyte * len(blob)).from_buffer_copy(blob)
    c = CRED(Type=1, TargetName=TARGET, CredentialBlobSize=len(blob), CredentialBlob=buf, Persist=2, UserName=ACCOUNT)
    if not adv.CredWriteW(ctypes.byref(c), 0):
        raise OSError("the credential store refused the write")


def _win_load():
    ctypes, CRED, adv = _win()
    p = ctypes.POINTER(CRED)()
    if not adv.CredReadW(TARGET, 1, 0, ctypes.byref(p)):
        return None
    try:
        blob = ctypes.string_at(p.contents.CredentialBlob, p.contents.CredentialBlobSize)
    finally:
        adv.CredFree(p)
    return _loads(blob.decode("utf-8", "replace"))


def _win_delete():
    _, _, adv = _win()
    return bool(adv.CredDeleteW(TARGET, 1, 0))


# ---- Mac: Keychain through the security tool

def _loads(text):
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def _run(runner, argv, **kw):
    return runner(argv, capture_output=True, text=True, **kw)


def store_save(conn, system=sys.platform, runner=subprocess.run):
    if STORE is not None:
        return STORE.save(conn)
    if _kind(system) == "win":
        return _win_save(conn)
    r = _run(runner, ["security", "add-generic-password", "-U", "-s", TARGET, "-a", ACCOUNT, "-w", json.dumps(conn)])
    if r.returncode != 0:
        raise OSError("the keychain refused the write")  # never the tool's own text: it could echo the command


def store_load(system=sys.platform, runner=subprocess.run):
    if STORE is not None:
        return STORE.load()
    if _kind(system) == "win":
        return _win_load()
    r = _run(runner, ["security", "find-generic-password", "-s", TARGET, "-a", ACCOUNT, "-w"])
    return _loads(r.stdout.strip()) if r.returncode == 0 else None


def store_delete(system=sys.platform, runner=subprocess.run):
    if STORE is not None:
        return bool(STORE.delete())
    if _kind(system) == "win":
        return _win_delete()
    return _run(runner, ["security", "delete-generic-password", "-s", TARGET, "-a", ACCOUNT]).returncode == 0


# ---- the clipboard

def _win_clip(set_text=None):
    import ctypes
    from ctypes import wintypes
    u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    u.GetClipboardData.restype = wintypes.HANDLE
    k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalLock.argtypes = [wintypes.HANDLE]
    k.GlobalUnlock.argtypes = [wintypes.HANDLE]
    if not u.OpenClipboard(None):
        raise OSError("the clipboard is busy")
    try:
        if set_text is not None:  # only ever used to clear
            u.EmptyClipboard()
            return ""
        h = u.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return ""
        p = k.GlobalLock(h)
        try:
            return ctypes.wstring_at(p)
        finally:
            k.GlobalUnlock(h)
    finally:
        u.CloseClipboard()


def clipboard_read(system=sys.platform, runner=subprocess.run):
    if _kind(system) == "win":
        return _win_clip()
    return _run(runner, ["pbpaste"]).stdout or ""


def clipboard_clear(system=sys.platform, runner=subprocess.run):
    if _kind(system) == "win":
        _win_clip("")
        return
    runner(["pbcopy"], input="", text=True)
