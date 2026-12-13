"""Tests for Tools/profile_tool.py. Offline: the portal is a stand-in (class Portal), every profile is built from the template, and
every file is in a temporary folder.

  python Tools/tests/test_profile_tool.py      prints "all tests passed"
"""
import contextlib, datetime, io, json, os, sys, tempfile
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
sys.path.insert(0, HERE)
import profile_tool as PT
import test_profile_check as TP

FAIL = []
SAMPLE = PT.normalize(TP.clean_unused(TP.fill(TP.TEMPLATE, TP.three_employers())))
NEWER = SAMPLE.replace("Location: Denver, CO", "Location: Boulder, CO")
STAMP = "2026-12-12 093005 local edit.txt"


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:600] if detail else ""))


class Portal:
    """The portal as the tool sees it: the three profile routes, answered as the portal's routes do."""

    def __init__(self, text, version, error=None, backend="db"):
        self.text, self.version, self.error, self.mode, self.sent = text, version, error, backend, []

    def backend(self):
        return self.mode

    def send(self, path, body, write=False):
        self.sent.append((path, body))
        if self.error:
            raise self.error
        if path == "/api/profile/read":
            if self.text is None:
                return {"text": None, "connected": True}
            return {"text": self.text, "version": self.version, "saved_at": "2026-12-12T09:00:00", "saved_by": "page", "connected": True}
        if path == "/api/profile/sections":
            if self.text is None or body["version"] != self.version:
                raise PT.platform_client.PlatformError("The profile was changed by someone else after you opened it. Nothing was changed.")
            header, parts = PT.sections(self.text)
            for change in body["sections"]:
                found = [s for s in parts if s["name"].upper() == change["section"].strip().upper()]
                if not found:
                    raise PT.platform_client.PlatformError('The profile has no section "%s". Nothing was changed.' % change["section"])
                found[0]["body"] = change["text"].strip("\n") + "\n\n"
            self.text = PT.normalize(header + "".join(s["heading"] + "\n" + s["body"] for s in parts))
            self.version += 1
            return {"ok": True, "version": self.version, "lines": []}
        if path == "/api/profile/upload":
            if self.text is not None:
                raise PT.platform_client.PlatformError("You already have a profile on the portal. Nothing was changed.")
            self.text, self.version = PT.normalize(body["text"]), 1
            return {"ok": True, "version": 1, "lines": []}
        raise PT.platform_client.PlatformError("Not found. Nothing was changed.")


def run(d, portal, *args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = PT.main(list(args), client=portal, folder=d, now=lambda: datetime.datetime(2026, 12, 12, 9, 30, 5))
    return rc, buf.getvalue()


def write(d, text, name="Candidate Profile - Alex.txt"):
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return p


def raw(p):
    with open(p, "rb") as f:
        return f.read()


def text_of(p):
    return raw(p).decode("utf-8")


def backups(d):
    folder = os.path.join(d, "Profile backups")
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def state(d):
    with open(os.path.join(d, "profile_state.json"), encoding="utf-8") as f:
        return json.load(f)


def test_the_tool_splits_as_the_portal_does():  # the portal's Task 1 test pins the same three names and the same count
    header, parts = PT.sections(PT.normalize(TP.TEMPLATE))
    n = [s["name"] for s in parts]
    check("the template's 17 headings", len(n) == 17 and n[:3] == ["NEEDED FOR YOUR FIRST RESUME OR EMAIL", "PERSONAL DETAILS", "EMPLOYER 1"]
          and "4. MY EMPLOYER OF RECORD" in n, n)
    check("the title line is the header, not a section", header.startswith("CANDIDATE PROFILE") and "PERSONAL DETAILS" not in header, header[:80])
    check("taken apart and put back unchanged", header + "".join(s["heading"] + "\n" + s["body"] for s in parts) == PT.normalize(TP.TEMPLATE))
    check("normalize: no byte-order mark, LF, one line end last", PT.normalize("﻿A\r\nB\rC  \n\n\n") == "A\nB\nC\n")
    check("the digest ignores line ends", PT.digest("A\r\nB\r\n") == PT.digest("A\nB\n") and len(PT.digest("A")) == 64
          and PT.digest("A\nB\n") != PT.digest("A\nC\n"))


def test_read_file_and_file_name():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "a.txt")
        for data, label in (("CANDIDATE PROFILE — A\n".encode("utf-8"), "UTF-8"), (b"\xef\xbb\xbf" + "CANDIDATE PROFILE — A\n".encode("utf-8"), "a byte-order mark"),
                            ("CANDIDATE PROFILE — A\n".encode("cp1252"), "ANSI")):
            with open(p, "wb") as f:
                f.write(data)
            check("read_file keeps the long dash: " + label, PT.normalize(PT.read_file(p)) == "CANDIDATE PROFILE — A\n", repr(PT.read_file(p)))
    check("spaces become underscores", PT.file_name(SAMPLE) == "Candidate Profile - Test_Person.txt", PT.file_name(SAMPLE))
    check("an empty Name gives Me", PT.file_name(SAMPLE.replace("Name: Test Person", "Name:")) == "Candidate Profile - Me.txt")
    check("the template's placeholder gives Me", PT.file_name(TP.TEMPLATE) == "Candidate Profile - Me.txt", PT.file_name(TP.TEMPLATE))
    check("plain ASCII letters and digits only", PT.file_name("Name: Zoë  O'Neil-2nd / x\n") == "Candidate Profile - Zoe_ONeil2nd_x.txt",
          PT.file_name("Name: Zoë  O'Neil-2nd / x\n"))
    check("a name the tools would not count as mine gives Me", PT.file_name("Name: Template\n") == "Candidate Profile - Me.txt")


def test_find():
    with tempfile.TemporaryDirectory() as d:
        write(d, TP.TEMPLATE, "Candidate Profile - TEMPLATE.txt")
        write(d, SAMPLE, "Candidate Profile - TestSample.txt")
        write(d, SAMPLE, "Test Person profile (download).txt")
        got = PT.find(d)
        check("the template, the sample and a download are not mine", got[0] is None and got[1].startswith("none yet"), got)
        p = write(d, SAMPLE)
        check("one profile", PT.find(d) == (p, ""), PT.find(d))
        write(d, SAMPLE, "Candidate Profile - Other.txt")
        got = PT.find(d)
        check("two profiles are a problem naming both", got[0] is None and got[1].startswith("more than one") and "Alex" in got[1] and "Other" in got[1], got)


def test_pull_prints_one_line_without_the_profile():
    with tempfile.TemporaryDirectory() as d:
        portal = Portal(SAMPLE, 3)
        rc, out = run(d, portal, "pull")  # d has no profile file
        check("one line, none of the profile", rc == 0 and len(out.splitlines()) == 1 and "Acme" not in out and "Test Person" not in out, out)
        made = os.path.join(d, "Candidate Profile - Test_Person.txt")
        check("the file is made from the Name field", os.path.isfile(made), os.listdir(d))
        check("it is the portal's text, with LF", raw(made) == SAMPLE.encode("utf-8"))
        check("the side file", state(d) == {"version": 3, "sha256": PT.digest(SAMPLE), "pulled_at": "2026-12-12 09:30"}, state(d))
        check("one read was sent", portal.sent == [("/api/profile/read", {})], portal.sent)
        check("no temporary file is left", not os.path.exists(os.path.join(d, "profile_state.tmp")))
    check("an empty Name gives Me", PT.file_name(SAMPLE.replace("Name: Test Person", "Name:")) == "Candidate Profile - Me.txt")


def test_equal_texts_write_nothing():
    with tempfile.TemporaryDirectory() as d:
        p = write(d, SAMPLE.replace("\n", "\r\n")); before = raw(p)
        rc, out = run(d, Portal(SAMPLE, 3), "pull")
        check("CRLF against LF alone is not a change", rc == 0 and raw(p) == before and state(d)["version"] == 3 and backups(d) == [], out)
        check("one line", len(out.splitlines()) == 1 and "Acme" not in out, out)


def test_unchanged_file_is_replaced():  # pull, then the portal moves to NEWER at version 4, then pull
    with tempfile.TemporaryDirectory() as d:
        p = write(d, SAMPLE.replace("\n", "\r\n"))
        portal = Portal(SAMPLE, 3)
        run(d, portal, "pull")
        portal.text, portal.version = NEWER, 4
        rc, out = run(d, portal, "pull")
        check("replaced with LF, no backup", rc == 0 and raw(p) == NEWER.encode("utf-8") and state(d)["version"] == 4 and backups(d) == [], out)
        check("the side file holds the new text's digest", state(d)["sha256"] == PT.digest(NEWER))
        check("one line, none of the profile", len(out.splitlines()) == 1 and "Boulder" not in out, out)


def test_local_edit_with_a_side_file_is_backed_up():  # pull, edit the file by hand, portal moves, pull
    with tempfile.TemporaryDirectory() as d:
        p = write(d, SAMPLE)
        portal = Portal(SAMPLE, 3)
        run(d, portal, "pull")
        edited = SAMPLE.replace("Phone: 555-0100", "Phone: 555-0199")
        write(d, edited)
        portal.text, portal.version = NEWER, 4
        rc, out = run(d, portal, "pull")
        check("the edit is kept under a name with the time", rc == 0 and backups(d) == [STAMP] and STAMP in out, (out, backups(d)))
        check("the backup is the edited file", text_of(os.path.join(d, "Profile backups", STAMP)) == edited)
        check("the file is the portal's", PT.normalize(text_of(p)) == NEWER and state(d)["version"] == 4)
        check("the tools still find exactly one profile", PT.find(d) == (p, ""), PT.find(d))
        check("one line, none of the profile", len(out.splitlines()) == 1 and "555-01" not in out, out)
        write(d, edited)  # a second edit in the same second never overwrites the first backup
        rc, out = run(d, portal, "pull")
        check("a second backup gets its own name", rc == 0 and len(backups(d)) == 2 and STAMP in backups(d), backups(d))


def test_no_side_file_never_replaces():
    with tempfile.TemporaryDirectory() as d:
        p = write(d, SAMPLE + "Certifications: local\n"); rc, out = run(d, Portal(SAMPLE, 3), "pull")
        check("nothing written, exit 1, both ways out named", rc == 1 and "Certifications: local" in text_of(p)
              and not os.path.exists(os.path.join(d, "profile_state.json")) and "--replace" in out and "save" in out, out)
        check("one line, nothing kept", len(out.splitlines()) == 1 and backups(d) == [], out)
        with open(os.path.join(d, "profile_state.json"), "w") as f:
            f.write("not json")
        check("an unreadable side file is no side file", run(d, Portal(SAMPLE, 3), "pull")[0] == 1 and backups(d) == [])
        with open(os.path.join(d, "profile_state.json"), "w") as f:
            json.dump({"version": "3", "sha256": 5}, f)
        check("a side file of another shape is no side file", run(d, Portal(SAMPLE, 3), "pull")[0] == 1 and backups(d) == []
              and "Certifications: local" in text_of(p))
        rc, out = run(d, Portal(SAMPLE, 3), "pull", "--replace")
        check("pull --replace replaces it", rc == 0 and PT.normalize(text_of(p)) == SAMPLE and state(d)["version"] == 3, out)
        kept = backups(d)
        check("and keeps the replaced file", len(kept) == 1 and kept[0] in out
              and "Certifications: local" in text_of(os.path.join(d, "Profile backups", kept[0])), (kept, out))


def test_locked_file():  # as the backup test, with PT.os.replace raising PermissionError
    with tempfile.TemporaryDirectory() as d:
        p = write(d, SAMPLE)
        portal = Portal(SAMPLE, 3)
        run(d, portal, "pull")
        edited = SAMPLE.replace("Phone: 555-0100", "Phone: 555-0199")
        write(d, edited)
        portal.text, portal.version = NEWER, 4
        before_state = state(d)
        real = PT.os.replace

        def locked(*a, **k):
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        PT.os.replace = locked
        try:
            rc, out = run(d, portal, "pull")
        finally:
            PT.os.replace = real
        check("nothing lost, nothing left behind", rc == 1 and "close" in out.lower() and text_of(p) == edited and state(d) == before_state
              and not os.path.exists(os.path.join(d, "profile_state.tmp")), out)
        check("one line, and no backup of a file that was not replaced", len(out.splitlines()) == 1 and backups(d) == [], (out, backups(d)))
        rc, out = run(d, portal, "pull")
        check("once it is closed the next pull does it", rc == 0 and PT.normalize(text_of(p)) == NEWER and backups(d) == [STAMP], out)


@contextlib.contextmanager
def no_open(name, mode):
    """Inside, the tool cannot open the file called name in this mode (a full disk, a folder that may not be written)."""
    def refuse(path, m="r", *a, **k):
        if os.path.basename(str(path)) == name and m == mode:
            raise OSError(28, "No space left on device")
        return open(path, m, *a, **k)
    PT.open = refuse
    try:
        yield
    finally:
        del PT.open


@contextlib.contextmanager
def patched(owner, name, fn):
    real = getattr(owner, name)
    setattr(owner, name, fn)
    try:
        yield
    finally:
        setattr(owner, name, real)


def refuse(*a, **k):
    raise OSError(13, "Permission denied")


def edited_after_a_pull(d):
    """(path, the hand-edited text, the portal now at NEWER version 4, the side file): the local-edit case, before the second pull."""
    p = write(d, SAMPLE)
    portal = Portal(SAMPLE, 3)
    run(d, portal, "pull")
    edited = SAMPLE.replace("Phone: 555-0100", "Phone: 555-0199")
    write(d, edited)
    portal.text, portal.version = NEWER, 4
    return p, edited, portal, state(d)


def test_a_backup_that_cannot_be_made_replaces_nothing():
    with tempfile.TemporaryDirectory() as d:
        p, edited, portal, before_state = edited_after_a_pull(d)
        with patched(PT.shutil, "copyfile", refuse):
            rc, out = run(d, portal, "pull")
        check("the edit stays in the file", rc == 1 and text_of(p) == edited and state(d) == before_state, out)
        check("nothing left behind, one line with what to do", not os.path.exists(os.path.join(d, "profile_state.tmp")) and backups(d) == []
              and len(out.splitlines()) == 1 and "Profile backups" in out and "run pull again" in out and "555-01" not in out, out)

        def half(src, dst):
            with open(dst, "wb") as f:
                f.write(b"half")
            raise OSError(28, "No space left on device")
        with patched(PT.shutil, "copyfile", half):
            rc, out = run(d, portal, "pull")
        check("a half-made copy is not kept as a backup", rc == 1 and backups(d) == [] and text_of(p) == edited, (out, backups(d)))


def test_a_temporary_file_that_cannot_be_written_replaces_nothing():
    with tempfile.TemporaryDirectory() as d:
        p, edited, portal, before_state = edited_after_a_pull(d)
        with no_open("profile_state.tmp", "wb"):
            rc, out = run(d, portal, "pull")
        check("the file and the side file are as they were", rc == 1 and text_of(p) == edited and state(d) == before_state, out)
        check("no partial file, no backup of a file that was not replaced", not os.path.exists(os.path.join(d, "profile_state.tmp")) and backups(d) == [], os.listdir(d))
        check("the line names the folder, not another program", len(out.splitlines()) == 1 and "folder could not be written" in out
              and "another program" not in out, out)
    with tempfile.TemporaryDirectory() as d:  # the same when the file would be created
        with no_open("profile_state.tmp", "wb"):
            rc, out = run(d, Portal(SAMPLE, 3), "pull")
        check("no file is created, nothing is left", rc == 1 and os.listdir(d) == [] and len(out.splitlines()) == 1
              and "folder could not be written" in out and "Test" not in out, (out, os.listdir(d)))


def test_a_file_that_cannot_be_read_changes_nothing():
    with tempfile.TemporaryDirectory() as d:
        p, edited, portal, before_state = edited_after_a_pull(d)
        with patched(PT, "read_file", refuse):
            rc, out = run(d, portal, "pull")
        check("nothing changed, one line", rc == 1 and text_of(p) == edited and state(d) == before_state and backups(d) == []
              and len(out.splitlines()) == 1 and "close" in out.lower(), out)


def test_a_side_file_that_cannot_be_written_is_one_plain_line():
    with tempfile.TemporaryDirectory() as d:
        p = write(d, SAMPLE.replace("\n", "\r\n")); before = raw(p)
        with no_open("profile_state.json", "w"):
            rc, out = run(d, Portal(SAMPLE, 3), "pull")
        check("equal texts: exit 1, one line, nothing else changes", rc == 1 and len(out.splitlines()) == 1 and "profile_state.json" in out
              and raw(p) == before and os.listdir(d) == [os.path.basename(p)], (out, os.listdir(d)))
    with tempfile.TemporaryDirectory() as d:
        p, edited, portal, before_state = edited_after_a_pull(d)
        with no_open("profile_state.json", "w"):
            rc, out = run(d, portal, "pull")
        check("after a replace: exit 1, one line naming the backup, the old side file stays", rc == 1 and len(out.splitlines()) == 1
              and "profile_state.json" in out and STAMP in out and state(d) == before_state, out)
        check("the file is the portal's and the edit is kept", PT.normalize(text_of(p)) == NEWER and backups(d) == [STAMP])
        rc, out = run(d, portal, "pull")
        check("the next pull finds them equal and records it", rc == 0 and state(d)["version"] == 4 and backups(d) == [STAMP], out)


def test_portal_not_reached_uses_the_local_file():
    with tempfile.TemporaryDirectory() as d:
        p = write(d, SAMPLE + "Certifications: local\n"); before = raw(p)
        for why in ("Not found. Nothing was changed.", "The platform could not be reached (gaierror). Nothing was changed; try again in a minute."):
            rc, out = run(d, Portal(SAMPLE, 3, error=PT.platform_client.PlatformError(why)), "pull")
            check("the local file is used and untouched", rc == 0 and "local" in out and raw(p) == before, out)
            check("one line, never pulled", len(out.splitlines()) == 1 and "never" in out and not os.path.exists(os.path.join(d, "profile_state.json")), out)
        portal = Portal(SAMPLE, 3, backend="none")
        check("not connected is the same, and nothing is sent", run(d, portal, "pull")[0] == 0 and portal.sent == [] and raw(p) == before)
    with tempfile.TemporaryDirectory() as d:
        write(d, SAMPLE)
        run(d, Portal(SAMPLE, 3), "pull")
        rc, out = run(d, Portal(SAMPLE, 3, error=PT.platform_client.PlatformError("Not found. Nothing was changed.")), "pull")
        check("it says when the file was last pulled", rc == 0 and "2026-12-12 09:30" in out, out)
        rc, out = run(d, Portal({"not": "a text"}, 3), "pull")
        check("an answer that is not a profile is the portal not reached", rc == 0 and "local" in out and len(out.splitlines()) == 1, out)


def test_no_profile_on_the_portal():
    with tempfile.TemporaryDirectory() as d:
        p = write(d, SAMPLE); before = raw(p)
        rc, out = run(d, Portal(None, 0), "pull")
        check("says where to go, changes nothing", rc == 0 and "My profile" in out and "/check-setup" in out and raw(p) == before, out)
        check("one line, no side file", len(out.splitlines()) == 1 and not os.path.exists(os.path.join(d, "profile_state.json")), out)


def test_two_profile_files():  # Review Focus 4
    with tempfile.TemporaryDirectory() as d:
        write(d, SAMPLE); write(d, SAMPLE + "Certifications: local\n", "Candidate Profile - Other.txt")
        portal = Portal(NEWER, 4)
        files = {n: raw(os.path.join(d, n)) for n in os.listdir(d)}
        for args in (("pull",), ("pull", "--replace"), ("save", "--section", "OPTIONAL"), ("first-move",)):
            rc, out = run(d, portal, *args)
            check(f"{args[0]}: nothing sent or changed, both files named", rc == 1 and "more than one" in out and "Other" in out and "Alex" in out
                  and portal.sent == [] and len(out.splitlines()) == 1, out)
        check("the folder is as it was", {n: raw(os.path.join(d, n)) for n in os.listdir(d)} == files, os.listdir(d))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
