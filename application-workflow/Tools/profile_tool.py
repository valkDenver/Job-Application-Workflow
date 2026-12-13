"""Keeps the Candidate Profile file in this folder equal to the profile on your portal. The portal is the only place the profile is
changed; the file here is a download that the modules read.

Usage (from the application-workflow folder; python3 on a Mac):
  python Tools/profile_tool.py pull [--replace]
        fetch the profile from the portal into the one "Candidate Profile - <name>.txt" here (made if there is none).
        A file changed here without a save is first copied to "Profile backups/<date time> local edit.txt".
        With no record of an earlier pull (profile_state.json) and a file that differs, nothing is written: save your sections,
        or give --replace to keep a copy in "Profile backups" and take the portal's text.
  python Tools/profile_tool.py save --section "<heading>" [--section "<heading>" ...]
        send those sections of the file to the portal as one save
  python Tools/profile_tool.py first-move
        upload the file when the portal has no profile yet

Every command prints exactly one line and never any of the profile's text. With more than one profile file here, nothing is sent
or changed. When the portal is not reached, or the tools are not connected, the file here is used as it is.
Exit code 0 = done or nothing to do, 1 = something for you to do first.

Python's standard library only.
"""
import argparse, datetime, glob, hashlib, json, os, re, shutil, sys, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import platform_client  # noqa: E402
import setup_check  # noqa: E402

STATE, TEMP, BACKUPS = "profile_state.json", "profile_state.tmp", "Profile backups"
# The same pattern and rules as the portal's portal_profile.normalize and portal_profile.split: the two must split a text alike.
HEADING = re.compile(r"^(?:\d+\.\s+)?[A-Z][A-Z0-9 &/'-]{4,}(?:$|\s*\()")


def normalize(text):
    """The stored form: no byte-order mark, LF line ends, no whitespace at the end of the text, one line end last."""
    if text.startswith("﻿"):
        text = text[1:]
    return text.replace("\r\n", "\n").replace("\r", "\n").rstrip() + "\n"


def is_heading(line):
    s = line.strip()
    return bool(HEADING.match(s) or s.startswith("VENDOR CALL FACTS")) and not s.startswith("CANDIDATE PROFILE")


def sections(text):
    """(header, [{"name", "heading", "body"}]): heading is the whole heading line, name the heading up to its first "(" or ",",
    body everything after the heading up to the next heading. The lines before the first heading are the header."""
    header, out = [], []
    for line in re.findall(r"[^\n]*\n|[^\n]+", text):
        if is_heading(line):
            heading = line[:-1] if line.endswith("\n") else line
            out.append({"name": re.split(r"[(,]", heading, maxsplit=1)[0].strip(), "heading": heading, "body": []})
        else:
            (out[-1]["body"] if out else header).append(line)
    for s in out:
        s["body"] = "".join(s["body"])
    return "".join(header), out


def digest(text):
    """SHA-256 of the normalized text, so line ends and a byte-order mark never count as a change."""
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()


def read_file(path):
    """The file's text: UTF-8 (a byte-order mark allowed); a file that is not valid UTF-8 (Notepad's ANSI) is read as cp1252."""
    with open(path, "rb") as f:
        data = f.read()
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def find(folder):
    """(path or None, problem): the one "Candidate Profile - *.txt" in the folder that is not the template or the sample, with
    setup_check.find_profile's messages."""
    mine = sorted(p for p in glob.glob(os.path.join(glob.escape(folder), "Candidate Profile - *.txt"))
                  if not any(w.lower() in os.path.basename(p).lower() for w in setup_check.NOT_MINE))
    if not mine:
        return None, "none yet; copy Candidate Profile - TEMPLATE.txt to Candidate Profile - <your name>.txt and fill it in"
    if len(mine) > 1:
        return None, "more than one (%s); give the one to use with --profile" % ", ".join(os.path.basename(p) for p in mine)
    return mine[0], ""


def file_name(text):
    """Candidate Profile - <Name>.txt from the profile's Name: value, spaces as underscores, plain ASCII letters and digits only;
    Candidate Profile - Me.txt when the value is empty, a [...] placeholder, or a name the tools would not count as a profile."""
    value = ""
    for line in normalize(text).split("\n"):
        m = re.match(r"^Name:(.*)$", line.strip())
        if m:
            value = m.group(1).strip()
            break
    if value.startswith("["):
        value = ""
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    name = "_".join(w for w in (re.sub(r"[^A-Za-z0-9]", "", w) for w in plain.split()) if w)
    if not name or any(w.lower() in name.lower() for w in setup_check.NOT_MINE):
        name = "Me"
    return "Candidate Profile - %s.txt" % name


def read_state(folder):
    """The side file as {"version", "sha256", "pulled_at"}, or None when there is none or it cannot be read as that."""
    try:
        with open(os.path.join(folder, STATE), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if (isinstance(data, dict) and isinstance(data.get("version"), int) and not isinstance(data.get("version"), bool)
            and isinstance(data.get("sha256"), str) and isinstance(data.get("pulled_at"), str)):
        return {"version": data["version"], "sha256": data["sha256"], "pulled_at": data["pulled_at"]}
    return None


def write_state(folder, version, text, now):
    """Records the version and the text the file now equals. OSError when the side file cannot be written."""
    with open(os.path.join(folder, STATE), "w", encoding="utf-8") as f:
        json.dump({"version": version, "sha256": digest(text), "pulled_at": now().strftime("%Y-%m-%d %H:%M")}, f)


class NotWritten(OSError):
    """The temporary file could not be written (the folder, not the profile file, is the problem)."""


def backup(folder, path, now):
    """Copies the file to Profile backups/<YYYY-MM-DD HHMMSS> local edit.txt, never over an earlier backup; the copy's path."""
    target = os.path.join(folder, BACKUPS)
    os.makedirs(target, exist_ok=True)
    stem = now().strftime("%Y-%m-%d %H%M%S") + " local edit"
    name, n = stem + ".txt", 1
    while os.path.exists(os.path.join(target, name)):
        n += 1
        name = "%s (%d).txt" % (stem, n)
    copy = os.path.join(target, name)
    try:
        shutil.copyfile(path, copy)
        with open(copy, "r+b") as f:  # on the disk before the file it copies is replaced
            os.fsync(f.fileno())
    except OSError:
        _drop_backup(copy)  # never a partial copy that reads as a backup
        raise
    return copy


def _drop_backup(kept):
    """Removes a backup made for a replace that then did not happen (the file itself still holds those lines)."""
    try:
        os.remove(kept)
        os.rmdir(os.path.dirname(kept))  # only when it is empty
    except OSError:
        pass


def replace_file(folder, path, text):
    """Writes the normalized text (UTF-8, LF) to a temporary file and moves it over path, so a crash never leaves no profile.
    The temporary file is on the disk (fsync) before the move. Either failure leaves the file as it was and no temporary file:
    NotWritten when the temporary file could not be written, another OSError when the move failed (the file is open in another
    program)."""
    temp = os.path.join(folder, TEMP)
    try:
        try:
            with open(temp, "wb") as f:
                f.write(normalize(text).encode("utf-8"))
                f.flush()
                os.fsync(f.fileno())
        except OSError as e:
            raise NotWritten(*e.args) from None
        os.replace(temp, path)
    except OSError:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise


def _say(code, message):
    print(" ".join(str(message).split()))  # always one line
    return code


NO_FOLDER = ("This folder could not be written to, so the profile file was not %s: check that the disk is not full and that you may "
             "write in this folder, and run pull again. Nothing was changed.")


def _record(folder, version, text, now, done):
    """Writes the side file and says the line `done`; when it cannot be written, one plain line and exit 1 (the profile file is
    left as it now is, and the next pull finds it equal to the portal's)."""
    try:
        write_state(folder, version, text, now)
    except OSError:
        return _say(1, "%s But the record of this pull (%s) could not be written in this folder: close any program using that "
                       "file and run pull again." % (done, STATE))
    return _say(0, done)


def _last_pulled(folder):
    st = read_state(folder)
    return "last pulled %s" % st["pulled_at"] if st else "never pulled from the portal"


def _local(folder, path, why):
    if path:
        return _say(0, "%s The local profile file is used as it is (%s)." % (why, _last_pulled(folder)))
    return _say(0, "%s There is no profile file in this folder yet; nothing was changed." % why)


def pull(client, folder, now, replace=False, path=None):
    """The file follows the portal; one line; 0, or 1 when the candidate must choose or close the file."""
    if client.backend() != "db":
        return _local(folder, path, "Your tools are not connected to your portal (type /connect).")
    try:
        answer = client.send("/api/profile/read", {})
    except platform_client.PlatformError as e:
        return _local(folder, path, "The portal's profile was not reached (%s)" % str(e).rstrip("."))
    text = answer.get("text") if isinstance(answer, dict) else ""
    if text is None:
        return _say(0, "There is no profile on your portal yet: fill in My profile on your portal, or run /check-setup to bring the "
                       "profile file here to it. Nothing was changed.")
    version = answer.get("version") if isinstance(answer, dict) else None
    if not isinstance(text, str) or not text.strip() or not isinstance(version, int) or isinstance(version, bool):
        return _local(folder, path, "The portal's answer could not be read.")
    text = normalize(text)
    if not path:
        target = os.path.join(folder, file_name(text))
        try:
            replace_file(folder, target, text)
        except OSError:
            return _say(1, NO_FOLDER % "created")
        return _record(folder, version, text, now, "Pulled: your profile file was created in this folder from the portal (version %d)." % version)
    try:
        local = read_file(path)
    except OSError:
        return _say(1, "The profile file could not be read: close it in any other program and run pull again. Nothing was changed.")
    if normalize(local) == text:
        return _record(folder, version, text, now, "Up to date: the profile file equals the portal's (version %d). The file was not "
                                                   "written." % version)
    st = read_state(folder)
    if st is None and not replace:
        return _say(1, "Nothing was changed: the profile file here differs from the portal's (version %d) and there is no record of "
                       "an earlier pull. Either send your sections with: profile_tool.py save --section \"<heading>\", or take the "
                       "portal's text with: profile_tool.py pull --replace (the file here is first copied to \"%s\")."
                    % (version, BACKUPS))
    kept = None
    if st is None or st["sha256"] != digest(local):
        try:
            kept = backup(folder, path, now)
        except OSError:
            return _say(1, "The profile file has changes that were not saved to the portal, and it could not be copied to \"%s\", "
                           "so it was not replaced: close any program using the \"%s\" folder and run pull again. Nothing was "
                           "changed." % (BACKUPS, BACKUPS))
    try:
        replace_file(folder, path, text)
    except OSError as e:
        if kept:
            _drop_backup(kept)
        if isinstance(e, NotWritten):
            return _say(1, NO_FOLDER % "replaced")
        return _say(1, "The profile file is open in another program: close it and run pull again. Nothing was changed.")
    if kept:
        return _record(folder, version, text, now,
                       "Pulled: the profile file now equals the portal's (version %d). It had changes that were not saved to the "
                       "portal; that file was kept as \"%s/%s\", so those lines can be saved as sections."
                       % (version, BACKUPS, os.path.basename(kept)))
    return _record(folder, version, text, now, "Pulled: the profile file now equals the portal's (version %d)." % version)


def main(argv=None, client=None, folder=None, now=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("pull").add_argument("--replace", action="store_true")
    sub.add_parser("save").add_argument("--section", action="append", required=True, metavar="HEADING")
    sub.add_parser("first-move")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    client = client or platform_client
    folder = folder or platform_client.APP_FOLDER
    now = now or datetime.datetime.now
    path, problem = find(folder)
    if problem.startswith("more than one"):  # checked first in every command: nothing is sent, nothing is changed
        names = problem[problem.index("(") + 1:problem.rindex(")")]
        return _say(1, "Nothing was sent or changed: there is more than one profile file in this folder (%s). Keep the one that is "
                       "yours here, move the others out of this folder, and run this again." % names)
    if a.command == "pull":
        return pull(client, folder, now, replace=a.replace, path=path)
    return _say(1, "%s is not in this version of the tools yet. Nothing was sent or changed." % a.command)


if __name__ == "__main__":
    sys.exit(main())
