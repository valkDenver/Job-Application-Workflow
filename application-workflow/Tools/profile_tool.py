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
Exit code 0 = done or nothing to do, 1 = something for you to do first, 2 = a section heading that is not in the file (save), or
no profile file to upload (first-move).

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


def _out(code, message):
    """A step's answer, (exit code, line), for the command to print: a command prints one line, whatever steps it ran."""
    return code, message


NO_FOLDER = ("This folder could not be written to, so the profile file was not %s: check that the disk is not full and that you may "
             "write in this folder, and run pull again. Nothing was changed.")


def _record(folder, version, text, now, done):
    """Writes the side file and answers the line `done`; when it cannot be written, one plain line and exit 1 (the profile file
    is left as it now is, and the next pull finds it equal to the portal's)."""
    try:
        write_state(folder, version, text, now)
    except OSError:
        return _out(1, "%s But the record of this pull (%s) could not be written in this folder: close any program using that "
                       "file and run pull again." % (done, STATE))
    return _out(0, done)


def _last_pulled(folder):
    st = read_state(folder)
    return "last pulled %s" % st["pulled_at"] if st else "never pulled from the portal"


def _local(folder, path, why):
    if path:
        return _out(0, "%s The local profile file is used as it is (%s)." % (why, _last_pulled(folder)))
    return _out(0, "%s There is no profile file in this folder yet; nothing was changed." % why)


def _sent_text(body):
    """A section's lines as save sends them: without blank lines at its ends."""
    return re.sub(r"\A(?:[ \t]*\n)+", "", body).rstrip()


def _rest_equal(local, text, sent):
    """True when the local text differs from the portal's text only by what the save sent. `sent` is {name in capitals: the text
    that was sent}. All of these must hold:
    - the lines above the first heading and every section not in `sent` are the same in both texts: the same sections in the same
      order, each with the same heading line and the same lines. Blank lines at a section's end are not compared (a section that
      is last in one text ends without them);
    - each sent section still reads in the local file as it was sent (the file was not changed after save read it); one sent
      empty (a removed EMPLOYER block) is still not in the file;
    - each sent section's heading line is the portal's (a save sends the lines under a heading, never the heading line itself, so
      words added to a heading line here are not on the portal)."""
    local_header, local_parts = sections(normalize(local))
    portal_header, portal_parts = sections(normalize(text))

    def rest(header, parts):
        return [header.rstrip()] + [(s["heading"].rstrip(), s["body"].rstrip()) for s in parts if s["name"].upper() not in sent]
    if rest(local_header, local_parts) != rest(portal_header, portal_parts):
        return False
    for name, was_sent in sent.items():
        here = [s for s in local_parts if s["name"].upper() == name]
        there = [s for s in portal_parts if s["name"].upper() == name]
        if not here:
            if was_sent != "":
                return False
            continue
        if len(here) != 1 or len(there) != 1 or _sent_text(here[0]["body"]) != was_sent:
            return False
        if here[0]["heading"].rstrip() != there[0]["heading"].rstrip():
            return False
    return True


def pull(client, folder, now, replace=False, path=None):
    """The file follows the portal; prints one line; 0, or 1 when the candidate must choose or close the file."""
    return _say(*_pull(client, folder, now, replace=replace, path=path))


def _pull(client, folder, now, replace=False, path=None, sent=None):
    """pull's work, answered as (exit code, line). `sent` (after a save): {name in capitals: text} of the sections that save
    sent; a difference inside them is the save's own edit and not a local edit, so with nothing else changed here (_rest_equal)
    the file is replaced without a backup."""
    if client.backend() != "db":
        return _local(folder, path, "Your tools are not connected to your portal (type /connect).")
    try:
        answer = client.send("/api/profile/read", {})
    except platform_client.PlatformError as e:
        return _local(folder, path, "The portal's profile was not reached (%s)" % str(e).rstrip("."))
    text = answer.get("text") if isinstance(answer, dict) else ""
    if text is None:
        return _out(0, "There is no profile on your portal yet: fill in My profile on your portal, or run /check-setup to bring the "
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
            return _out(1, NO_FOLDER % "created")
        return _record(folder, version, text, now, "Pulled: your profile file was created in this folder from the portal (version %d)." % version)
    try:
        local = read_file(path)
    except OSError:
        return _out(1, "The profile file could not be read: close it in any other program and run pull again. Nothing was changed.")
    if normalize(local) == text:
        return _record(folder, version, text, now, "Up to date: the profile file equals the portal's (version %d). The file was not "
                                                   "written." % version)
    st = read_state(folder)
    if st is None and not replace:
        return _out(1, "Nothing was changed: the profile file here differs from the portal's (version %d) and there is no record of "
                       "an earlier pull. Either send your sections with: profile_tool.py save --section \"<heading>\", or take the "
                       "portal's text with: profile_tool.py pull --replace (the file here is first copied to \"%s\")."
                    % (version, BACKUPS))
    kept = None
    if (st is None or st["sha256"] != digest(local)) and not (sent and _rest_equal(local, text, sent)):
        try:
            kept = backup(folder, path, now)
        except OSError:
            return _out(1, "The profile file has changes that were not saved to the portal, and it could not be copied to \"%s\", "
                           "so it was not replaced: close any program using the \"%s\" folder and run pull again. Nothing was "
                           "changed." % (BACKUPS, BACKUPS))
    try:
        replace_file(folder, path, text)
    except OSError as e:
        if kept:
            _drop_backup(kept)
        if isinstance(e, NotWritten):
            return _out(1, NO_FOLDER % "replaced")
        return _out(1, "The profile file is open in another program: close it and run pull again. Nothing was changed.")
    if kept:
        return _record(folder, version, text, now,
                       "Pulled: the profile file now equals the portal's (version %d). It had changes that were not saved to the "
                       "portal; that file was kept as \"%s/%s\", so those lines can be saved as sections."
                       % (version, BACKUPS, os.path.basename(kept)))
    return _record(folder, version, text, now, "Pulled: the profile file now equals the portal's (version %d)." % version)


NOT_CONNECTED = "Your tools are not connected to your portal (type /connect). Nothing was sent or changed."
EMPLOYER = re.compile(r"^EMPLOYER \d+$")


def _name(heading):
    """A heading as given on the command line, as sections() names it: up to its first "(" or ",", in capitals."""
    return re.split(r"[(,]", heading, maxsplit=1)[0].strip().upper()


def _refused(answer):
    """The line for an answer that is not {"ok": True, ...}: the portal's message, never the profile text that came with it."""
    message = answer.get("message") if isinstance(answer, dict) else None
    return str(message) if message and isinstance(message, str) else "The portal's answer could not be read. Run pull to see what is on the portal."


def save(client, folder, now, path, headings):
    """Sends the named sections of the file as one save, then pulls; (exit code, line). 2 = a heading that cannot be sent."""
    st = read_state(folder)
    if not path or st is None:
        return _out(1, "Run pull first (profile_tool.py pull): there is no %s in this folder, so the version on the portal is not "
                       "known. Nothing was sent or changed." % ("profile file" if not path else "record of an earlier pull"))
    if client.backend() != "db":
        return _out(1, NOT_CONNECTED)
    try:
        local = read_file(path)
    except OSError:
        return _out(1, "The profile file could not be read: close it in any other program and run save again. Nothing was sent or changed.")
    parts = sections(normalize(local))[1]
    wanted, changes = [], []
    for h in headings:
        if _name(h) and _name(h) not in wanted:
            wanted.append(_name(h))
    for name in wanted:
        found = [s for s in parts if s["name"].upper() == name]
        if len(found) > 1:
            return _out(2, "The profile file has the heading %s %d times, so that section cannot be sent: keep one of them and run "
                           "save again. Nothing was sent or changed." % (name, len(found)))
        if found:
            changes.append({"section": found[0]["name"], "text": _sent_text(found[0]["body"])})
        elif EMPLOYER.match(name):
            changes.append({"section": name, "text": ""})  # a block removed from the file: saved empty, the portal removes it
        else:
            return _out(2, "The profile file has no section with the heading %s: give the heading as it is written in the file. "
                           "Nothing was sent or changed." % name)
    if not changes:
        return _out(2, "No section heading was given. Nothing was sent or changed.")
    try:
        answer = client.send("/api/profile/sections", {"version": st["version"], "sections": changes}, write=True)
    except platform_client.PlatformError as e:
        return _out(1, "Not saved: %s" % e)
    if not isinstance(answer, dict) or answer.get("ok") is not True:
        return _out(1, "Not saved: %s The profile file here was not changed." % _refused(answer))
    version, lines = answer.get("version"), answer.get("lines")
    done = "Saved %s to the portal%s; %s came back." % (
        "1 section" if len(changes) == 1 else "%d sections" % len(changes),
        " (version %d)" % version if isinstance(version, int) and not isinstance(version, bool) else "",
        "1 check line" if isinstance(lines, list) and len(lines) == 1 else "%d check lines" % (len(lines) if isinstance(lines, list) else 0))
    code, line = _pull(client, folder, now, path=path, sent=dict((c["section"].upper(), c["text"]) for c in changes))
    return _out(code, "%s %s" % (done, line))


def first_move(client, folder, now, path):
    """Uploads the file when the portal has no profile, then pulls; (exit code, line). 2 = no profile file here."""
    if not path:
        return _out(2, "There is no profile file in this folder to upload: type /profile to build it. Nothing was sent or changed.")
    if client.backend() != "db":
        return _out(1, NOT_CONNECTED)
    try:
        answer = client.send("/api/profile/read", {})
    except platform_client.PlatformError as e:
        return _out(1, "Nothing was uploaded: %s" % e)
    if not isinstance(answer, dict) or "text" not in answer or not isinstance(answer.get("text"), (str, type(None))):
        return _out(1, "Nothing was uploaded: the portal's answer could not be read. Try again in a minute.")
    if answer["text"] is not None:
        return _out(1, "Nothing was uploaded: there is already a profile on your portal. Run pull (profile_tool.py pull) to bring "
                       "the file here to it.")
    try:
        text = normalize(read_file(path))
    except OSError:
        return _out(1, "The profile file could not be read: close it in any other program and run this again. Nothing was uploaded.")
    try:
        answer = client.send("/api/profile/upload", {"text": text}, write=True)
    except platform_client.PlatformError as e:
        return _out(1, "Not uploaded: %s" % e)
    if not isinstance(answer, dict) or answer.get("ok") is not True:
        return _out(1, "Not uploaded: %s" % _refused(answer))
    # --replace: with no record of a pull yet, a file that is not equal to what the portal stored is copied to the backups first
    code, line = _pull(client, folder, now, replace=True, path=path)
    return _out(code, "Uploaded: your profile is now on your portal. %s" % line)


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
    if a.command == "save":
        return _say(*save(client, folder, now, path, a.section))
    return _say(*first_move(client, folder, now, path))


if __name__ == "__main__":
    sys.exit(main())
