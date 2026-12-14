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
    """The portal as the tool sees it: the three profile routes. A profile that is read, saved or uploaded is answered as the
    portal's routes answer it. A refusal is not: this class raises it as a PlatformError (a stale version, a section the
    profile does not have, a second upload, an unknown path), which is how the tool sees an answer the client could not
    take. The portal's routes themselves answer a refusal with {"ok": False, "message", ...}; the tests of that form return
    it from a subclass (Refusing)."""

    def __init__(self, text, version, error=None, backend="db"):
        self.text, self.version, self.error, self.mode, self.sent = text, version, error, backend, []
        self.lose_answer = False  # True: a save is applied, then its answer is lost on the way back
        self.lines = []  # the check lines a save or an upload answers with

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
                if change["text"] == "" and found[0]["name"].startswith("EMPLOYER "):
                    parts.remove(found[0])  # an EMPLOYER block saved empty is removed
                else:
                    found[0]["body"] = change["text"].strip("\n") + "\n\n"
            self.text = PT.normalize(header + "".join(s["heading"] + "\n" + s["body"] for s in parts))
            self.version += 1
            if self.lose_answer:
                raise PT.platform_client.PlatformError("The platform did not answer in time; the change may or may not be saved. "
                                                       "Check with get before repeating it.")
            return {"ok": True, "version": self.version, "lines": list(self.lines)}
        if path == "/api/profile/upload":
            if self.text is not None:
                raise PT.platform_client.PlatformError("You already have a profile on the portal. Nothing was changed.")
            self.text, self.version = PT.normalize(body["text"]), 1
            return {"ok": True, "version": 1, "lines": list(self.lines)}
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
    check("an EMPLOYER heading is counted with the digits 0-9 only, as the portal does (not every character Unicode calls a digit)",
          PT.EMPLOYER.match("EMPLOYER 12") and not PT.EMPLOYER.match("EMPLOYER \u0663") and not PT.EMPLOYER.match("EMPLOYER \uff11"))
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
        check("nothing written, exit 1, the one way out named", rc == 1 and "Certifications: local" in text_of(p)
              and not os.path.exists(os.path.join(d, "profile_state.json")) and "pull --replace" in out and "Profile backups" in out
              and "save" not in out, out)
        check("one line, nothing kept", len(out.splitlines()) == 1 and backups(d) == [], out)
        portal = Portal(SAMPLE, 3)  # save is no way out of this state (no record of a pull), so pull's line must not offer it
        rc, out = run(d, portal, "save", "--section", "OPTIONAL")
        check("save in that state refuses with Run pull first", rc == 1 and out.startswith("Run pull first") and portal.sent == []
              and "Certifications: local" in text_of(p) and backups(d) == [], out)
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
            check("the reason reads as a sentence of its own, with no bracket around the portal's line",
                  "was not reached: " + why.rstrip(".") + ". The local profile file is used as it is (" in out, out)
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
        check("says where to go, changes nothing", rc == 0 and "My profile" not in out and "Marketing profile" not in out and raw(p) == before and out.strip() == "There is no profile "
              "on your portal yet: run /check-setup to bring the profile file here to it. Nothing was changed.", out)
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


LAYOUT = SAMPLE.replace("Resume template: \n", "Resume template: modern\n")
LAYOUT_AND_OPTIONAL = LAYOUT.replace("Certifications: \n", "Certifications: Example Certificate\n")
LAYOUT_LOOSE = LAYOUT.replace("RESUME LAYOUT\n", "RESUME LAYOUT\n\n")  # a blank line the save does not send: the portal's text differs


def pulled(d, text=SAMPLE, version=3):
    """(path, portal): a folder whose profile file was just pulled from the portal."""
    p = write(d, text)
    portal = Portal(text, version)
    run(d, portal, "pull")
    portal.sent = []
    return p, portal


def test_save_sends_only_the_named_sections():  # pull first; then edit RESUME LAYOUT and OPTIONAL in the file
    with tempfile.TemporaryDirectory() as d:
        p, portal = pulled(d)
        portal.lines = ["PERSONAL DETAILS: LinkedIn is missing", "EMPLOYER 4: empty"]
        write(d, LAYOUT_AND_OPTIONAL.replace("\n", "\r\n"))
        rc, out = run(d, portal, "save", "--section", "resume layout", "--section", "OPTIONAL")
        check("a save and then a pull were sent", [x[0] for x in portal.sent] == ["/api/profile/sections", "/api/profile/read"], portal.sent)
        path, body = portal.sent[-2]  # the save; the last request is the pull after it
        check("one request, the side file's version, those two sections only", rc == 0 and path == "/api/profile/sections" and body["version"] == 3
              and [s["section"] for s in body["sections"]] == ["RESUME LAYOUT", "OPTIONAL"] and "Acme" not in json.dumps(body), (rc, out, body))
        check("each text is the section's body without blank lines at its ends", [s["text"] for s in body["sections"]]
              == ["Resume template: modern", "Education: \nCertifications: Example Certificate"], body)
        check("one line, none of the profile", len(out.splitlines()) == 1 and "modern" not in out and "LinkedIn" not in out, out)
        check("the line has the new version and how many check lines", "version 4" in out and "2 check lines" in out, out)
        check("its own edit is not a local edit: no backup, the new version kept", backups(d) == [] and state(d)["version"] == 4, backups(d))
        check("the texts are equal, so the file was not written", raw(p) == LAYOUT_AND_OPTIONAL.replace("\n", "\r\n").encode("utf-8")
              and portal.text == LAYOUT_AND_OPTIONAL and state(d)["sha256"] == PT.digest(LAYOUT_AND_OPTIONAL))
        check("the next pull changes nothing", run(d, portal, "pull")[0] == 0 and backups(d) == []
              and raw(p) == LAYOUT_AND_OPTIONAL.replace("\n", "\r\n").encode("utf-8"))
    with tempfile.TemporaryDirectory() as d:  # the portal stores the sent section a little differently: the file follows it
        p, portal = pulled(d)
        write(d, LAYOUT_LOOSE.replace("\n", "\r\n"))
        rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        check("the file is replaced with the portal's text, with LF, and no backup", rc == 0 and raw(p) == LAYOUT.encode("utf-8")
              and backups(d) == [] and state(d) == {"version": 4, "sha256": PT.digest(LAYOUT), "pulled_at": "2026-12-12 09:30"}
              and not os.path.exists(os.path.join(d, "profile_state.tmp")), (out, backups(d)))
        check("one line", len(out.splitlines()) == 1 and "modern" not in out, out)
    with tempfile.TemporaryDirectory() as d:  # the heading given twice, and as the whole heading line
        p, portal = pulled(d)
        write(d, LAYOUT_AND_OPTIONAL)
        rc, out = run(d, portal, "save", "--section", "OPTIONAL (only if you want them on the resume; Prompt 3 never invents these)",
                      "--section", "optional")
        check("a heading given twice is sent once", rc == 0 and [s["section"] for s in portal.sent[0][1]["sections"]] == ["OPTIONAL"], (out, portal.sent))
        check("the edit that was not sent is kept in a backup", len(backups(d)) == 1, backups(d))


def test_lost_answer_after_the_server_saved():  # the stand-in applies the save, then raises PlatformError("...may or may not be saved...")
    with tempfile.TemporaryDirectory() as d:
        p, portal = pulled(d)
        write(d, LAYOUT)
        portal.lose_answer = True
        rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        check("reported, nothing changed locally", rc == 1 and state(d)["version"] == 3 and "may or may not be saved" in out
              and text_of(p) == LAYOUT and len(out.splitlines()) == 1 and backups(d) == [], out)
        check("no pull after a save that was not answered", [x[0] for x in portal.sent] == ["/api/profile/sections"], portal.sent)
        rc, out = run(d, portal, "pull")
        check("the next pull finds the texts equal: no backup, the version caught up", rc == 0 and backups(d) == [] and state(d)["version"] == 4, out)


def test_refused_save_changes_nothing():  # the portal moved to version 4 after the pull
    with tempfile.TemporaryDirectory() as d:
        p, portal = pulled(d)
        write(d, LAYOUT)
        portal.text, portal.version = NEWER, 4
        before = open(p, "rb").read(), state(d)
        rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        check("the message, and nothing changed locally", rc == 1 and "changed by someone else" in out and (open(p, "rb").read(), state(d)) == before, out)
        check("one line, no pull, no backup, the portal as it was", len(out.splitlines()) == 1 and len(portal.sent) == 1 and backups(d) == []
              and portal.text == NEWER, (out, portal.sent))

        class Refusing(Portal):  # the route's own refusal, answered as {"ok": False, "message", "current"}
            def send(self, path, body, write=False):
                if path == "/api/profile/sections":
                    self.sent.append((path, body))
                    return {"ok": False, "message": "The profile was changed by someone else after you opened it.",
                            "current": {"text": self.text, "version": self.version}}
                return Portal.send(self, path, body, write)
        portal = Refusing(NEWER, 4)
        rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        check("ok false: the message only, nothing changed locally", rc == 1 and "changed by someone else" in out and "Boulder" not in out
              and len(out.splitlines()) == 1 and (open(p, "rb").read(), state(d)) == before and len(portal.sent) == 1, out)


def test_unsaved_edit_elsewhere_is_backed_up():  # Review Focus 1: edit RESUME LAYOUT and add "my unsaved line" to 1. BACKGROUND, save only RESUME LAYOUT
    with tempfile.TemporaryDirectory() as d:
        p, portal = pulled(d)
        edited = LAYOUT.replace("\n2. AUTHORIZATION", "my unsaved line\n\n2. AUTHORIZATION")
        check("the test's edit is in 1. BACKGROUND", edited != LAYOUT and "my unsaved line" in [s for s in PT.sections(edited)[1] if s["name"] == "1. BACKGROUND"][0]["body"])
        write(d, edited)
        rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        kept = backups(d)
        check("the other edit is kept in a backup and named in the line", rc == 0 and len(kept) == 1 and kept[0] in out
              and "my unsaved line" in open(os.path.join(d, "Profile backups", kept[0]), encoding="utf-8").read(), (out, kept))
        check("one line, none of the profile; the file is the portal's", len(out.splitlines()) == 1 and "unsaved" not in out
              and text_of(p) == LAYOUT and portal.text == LAYOUT and state(d)["version"] == 4, out)
    with tempfile.TemporaryDirectory() as d:  # words added to the sent section's own heading line are not sent, so they are kept
        p, portal = pulled(d)
        edited = LAYOUT.replace("RESUME LAYOUT\n", "RESUME LAYOUT (my note)\n")
        write(d, edited)
        rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        kept = backups(d)
        check("a changed heading line of a sent section is kept in a backup", rc == 0 and len(kept) == 1 and kept[0] in out
              and "RESUME LAYOUT (my note)" in text_of(os.path.join(d, "Profile backups", kept[0])) and text_of(p) == LAYOUT
              and "my note" not in out, (out, kept))
    with tempfile.TemporaryDirectory() as d:  # the file is changed after save read it and before the pull re-reads it
        p, portal = pulled(d)
        write(d, LAYOUT)
        real_send = portal.send

        def send_then_edit(path, body, write=False):
            answer = real_send(path, body, write)
            if path == "/api/profile/sections":
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(LAYOUT.replace("Resume template: modern", "Resume template: compact"))
            return answer
        portal.send = send_then_edit
        rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        kept = backups(d)
        check("a sent section changed here after the send is kept in a backup", rc == 0 and len(kept) == 1 and kept[0] in out
              and "Resume template: compact" in text_of(os.path.join(d, "Profile backups", kept[0])) and text_of(p) == LAYOUT
              and portal.text == LAYOUT, (out, kept))
    with tempfile.TemporaryDirectory() as d:  # an EMPLOYER block sent empty that is back in the file before the pull
        p, portal = pulled(d)
        h, parts = PT.sections(SAMPLE)
        write(d, h + "".join(s["heading"] + "\n" + s["body"] for s in parts if s["name"] != "EMPLOYER 5"))
        real_send = portal.send

        def send_then_restore(path, body, write=False):
            answer = real_send(path, body, write)
            if path == "/api/profile/sections":
                with open(p, "w", encoding="utf-8", newline="") as f:
                    f.write(SAMPLE.replace("EMPLOYER 5 (earliest)\n", "EMPLOYER 5 (earliest)\nmy unsaved line\n"))
            return answer
        portal.send = send_then_restore
        rc, out = run(d, portal, "save", "--section", "EMPLOYER 5")
        check("a block sent as removed that is in the file again is kept in a backup", rc == 0 and len(backups(d)) == 1
              and "EMPLOYER 5" not in text_of(p)
              and "my unsaved line" in text_of(os.path.join(d, "Profile backups", backups(d)[0])), (out, backups(d)))
    with tempfile.TemporaryDirectory() as d:  # the same for an edit in the lines above the first heading
        p, portal = pulled(d)
        write(d, LAYOUT.replace("Everything here is treated as fact.", "Everything here is treated as fact. My unsaved note."))
        rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        check("an edit above the first heading is kept in a backup", rc == 0 and len(backups(d)) == 1 and backups(d)[0] in out, (out, backups(d)))
    with tempfile.TemporaryDirectory() as d:  # and for a section that was removed from the file without a save
        p, portal = pulled(d)
        h, parts = PT.sections(LAYOUT)
        write(d, h + "".join(s["heading"] + "\n" + s["body"] for s in parts if s["name"] != "6. STANDARD ANSWERS"))
        rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        check("a section deleted here without a save: the file is kept in a backup", rc == 0 and len(backups(d)) == 1
              and "6. STANDARD ANSWERS" in text_of(p), (out, backups(d)))
    with tempfile.TemporaryDirectory() as d:  # the backup cannot be made: the save is on the portal, the file is not replaced
        p, portal = pulled(d)
        edited = LAYOUT.replace("\n2. AUTHORIZATION", "my unsaved line\n\n2. AUTHORIZATION")
        write(d, edited)
        with patched(PT.shutil, "copyfile", refuse):
            rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        check("no backup, no replace: exit 1, the edit stays in the file", rc == 1 and text_of(p) == edited and backups(d) == []
              and len(out.splitlines()) == 1 and "version 4" in out and state(d)["version"] == 3, out)
    with tempfile.TemporaryDirectory() as d:  # the temporary file cannot be written
        p, portal = pulled(d)
        write(d, LAYOUT_LOOSE)
        with no_open("profile_state.tmp", "wb"):
            rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        check("a folder that cannot be written: exit 1, one line, the file as it was", rc == 1 and len(out.splitlines()) == 1
              and "folder could not be written" in out and text_of(p) == LAYOUT_LOOSE and state(d)["version"] == 3 and backups(d) == [], out)
        with patched(PT.os, "replace", refuse):
            rc, out = run(d, portal, "pull")
        check("a file open in another program: not replaced", rc == 1 and text_of(p) == LAYOUT_LOOSE and "close" in out.lower(), out)
    with tempfile.TemporaryDirectory() as d:  # the side file cannot be written after the save
        p, portal = pulled(d)
        write(d, LAYOUT.replace("\n", "\r\n"))
        with no_open("profile_state.json", "w"):
            rc, out = run(d, portal, "save", "--section", "RESUME LAYOUT")
        check("a side file that cannot be written: exit 1, one plain line", rc == 1 and len(out.splitlines()) == 1 and "profile_state.json" in out
              and PT.normalize(text_of(p)) == LAYOUT and "version 4" in out, out)


def test_save_needs_a_pull_and_real_sections():
    with tempfile.TemporaryDirectory() as d2:
        p = write(d2, LAYOUT); before = raw(p)
        portal = Portal(SAMPLE, 3)
        rc, out = run(d2, portal, "save", "--section", "OPTIONAL")
        check("no side file: run pull first", rc == 1 and portal.sent == [] and "pull" in out and len(out.splitlines()) == 1 and raw(p) == before, out)
    with tempfile.TemporaryDirectory() as d2:
        portal = Portal(SAMPLE, 3)
        rc, out = run(d2, portal, "save", "--section", "OPTIONAL")
        check("no profile file: run pull first", rc == 1 and portal.sent == [] and "pull" in out and os.listdir(d2) == [], out)
    with tempfile.TemporaryDirectory() as d:
        p, portal = pulled(d)
        before = raw(p), state(d)
        rc, out = run(d, portal, "save", "--section", "HOBBIES", "--section", "OPTIONAL")
        check("an unknown section is named, nothing sent", rc == 2 and "HOBBIES" in out and portal.sent == [] and len(out.splitlines()) == 1
              and (raw(p), state(d)) == before, out)
        rc, out = run(d, portal, "save", "--section", "EMPLOYER 5")
        check("a section that is in the file is sent with its text", rc == 0 and portal.sent[-2][1]["sections"][0]["text"].startswith("Employer / client name:"), portal.sent)
        portal.mode = "none"
        portal.sent = []
        rc, out = run(d, portal, "save", "--section", "OPTIONAL")
        check("not connected: nothing sent, says to connect", rc == 1 and portal.sent == [] and "/connect" in out and len(out.splitlines()) == 1, out)
        portal.mode = "db"
        h, parts = PT.sections(text_of(p))
        write(d, h + "".join(s["heading"] + "\n" + s["body"] for s in parts if s["name"] != "EMPLOYER 5"))
        rc, out = run(d, portal, "save", "--section", "employer 5")  # after deleting that block from the file
        check("a removed EMPLOYER block is sent empty", rc == 0 and portal.sent[-2][1]["sections"] == [{"section": "EMPLOYER 5", "text": ""}], (out, portal.sent))
        check("and the removal is not a local edit", backups(d) == [] and "EMPLOYER 5" not in text_of(p) and text_of(p) == portal.text, backups(d))
        write(d, text_of(p) + "\nOPTIONAL\nEducation: twice\n")
        portal.sent = []
        rc, out = run(d, portal, "save", "--section", "OPTIONAL")
        check("a heading that is in the file twice is not sent", rc == 2 and portal.sent == [] and "OPTIONAL" in out and len(out.splitlines()) == 1, out)


def test_first_move():
    with tempfile.TemporaryDirectory() as d:
        p = write(d, SAMPLE.replace("\n", "\r\n")); before = raw(p)
        portal = Portal(None, 0)
        rc, out = run(d, portal, "first-move")
        check("uploads the local file, then pulls", rc == 0 and portal.text == SAMPLE and state(d)["version"] == 1 and len(out.splitlines()) == 1, out)
        check("read, upload, read; the file not written; none of the profile in the line", [x[0] for x in portal.sent]
              == ["/api/profile/read", "/api/profile/upload", "/api/profile/read"] and raw(p) == before and backups(d) == [] and "Acme" not in out, (out, portal.sent))
        portal = Portal(NEWER, 2)
        rc, out = run(d, portal, "first-move")
        check("refuses when the portal has a profile", rc == 1 and "pull" in out and not any(path.endswith("/upload") for path, _ in portal.sent)
              and raw(p) == before and state(d)["version"] == 1 and len(out.splitlines()) == 1, out)
        portal = Portal(None, 0, error=PT.platform_client.PlatformError("The platform could not be reached (gaierror)."))
        rc, out = run(d, portal, "first-move")
        check("the portal not reached: nothing uploaded", rc == 1 and "could not be reached" in out and not any(path.endswith("/upload") for path, _ in portal.sent), out)
        portal = Portal({"not": "a text"}, 3)
        rc, out = run(d, portal, "first-move")
        check("an answer that cannot be read: nothing uploaded, and it says so", rc == 1 and len(portal.sent) == 1 and len(out.splitlines()) == 1
              and "could not be read" in out and "already" not in out, out)
        portal = Portal(None, 0, backend="none")
        rc, out = run(d, portal, "first-move")
        check("not connected: nothing sent", rc == 1 and portal.sent == [] and "/connect" in out, out)

        class Refusing(Portal):
            def send(self, path, body, write=False):
                if path == "/api/profile/upload":
                    self.sent.append((path, body))
                    return {"ok": False, "message": "This text has no section heading, so it was not stored."}
                return Portal.send(self, path, body, write)
        portal = Refusing(None, 0)
        rc, out = run(d, portal, "first-move")
        check("a refused upload: the message, no pull", rc == 1 and "no section heading" in out and len(portal.sent) == 2 and len(out.splitlines()) == 1, out)
    with tempfile.TemporaryDirectory() as empty:
        portal = Portal(None, 0)
        rc, out = run(empty, portal, "first-move")
        check("no local file", rc == 2 and "/profile" in out and portal.sent == [] and len(out.splitlines()) == 1, out)


def test_first_move_reads_a_notepad_file():  # Review Focus 3: SAMPLE written with encoding="cp1252" (its title line has the long dash)
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "Candidate Profile - Alex.txt")
        with open(p, "w", encoding="cp1252", newline="\r\n") as f:
            f.write(SAMPLE)
        check("the file is not UTF-8", b"\x97" in raw(p))
        portal = Portal(None, 0)
        rc, out = run(d, portal, "first-move")
        check("the long dash arrives intact", rc == 0 and portal.text == SAMPLE and portal.text.startswith("CANDIDATE PROFILE \u2014 "), out)
        check("the file still reads as the portal's text, and the pull is recorded", PT.normalize(PT.read_file(p)) == SAMPLE
              and state(d)["version"] == 1)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
