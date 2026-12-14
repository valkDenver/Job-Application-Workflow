"""Tests for the commands (Claude Code skills) in application-workflow/.claude/skills/<name>/SKILL.md (T19): every command exists, has a description, and points
only to prompts, tools, tracker_tool subcommands, Module 04 sections and other commands that really exist; no name clashes with a
Claude Code built-in command. Offline; reads files only.

  python Tools/tests/test_commands.py      prints "all tests passed"
"""
import os, re, sys
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
FOLDER = os.path.dirname(TOOLS)
SKILLS = os.path.join(FOLDER, ".claude", "skills")
sys.path.insert(0, TOOLS)
import tracker_tool as T

FAIL = []
EXPECTED = ["setup", "profile", "check-setup", "call-prep", "build-resume", "email-draft", "email-follow-up", "email-sent", "my-progress", "connect"]
BUILT_IN = {"add-dir", "agents", "bug", "clear", "compact", "config", "context", "cost", "doctor", "exit", "export", "help", "hooks", "ide",
            "init", "install-github-app", "login", "logout", "mcp", "memory", "model", "output-style", "permissions", "plugin", "pr-comments",
            "release-notes", "resume", "review", "rewind", "security-review", "status", "statusline", "terminal-setup", "upgrade", "usage", "vim"}


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:400] if detail else ""))


def read(name):
    return open(os.path.join(SKILLS, name, "SKILL.md"), encoding="utf-8").read()


def subcommands():
    """tracker_tool.py's subcommand names, from its argument parser."""
    import argparse
    names = set()
    orig = argparse.ArgumentParser.parse_args
    try:
        def grab(self, args=None, namespace=None):
            for act in self._actions:
                if isinstance(act, argparse._SubParsersAction):
                    names.update(act.choices)
            raise SystemExit(0)
        argparse.ArgumentParser.parse_args = grab
        try:
            T.main(["summary", "x"])
        except SystemExit:
            pass
    finally:
        argparse.ArgumentParser.parse_args = orig
    return names


def test_commands():
    have = sorted(d for d in os.listdir(SKILLS) if os.path.isfile(os.path.join(SKILLS, d, "SKILL.md")))
    check("no old .claude/commands folder (a skill and a command of the same name clash)",
          not os.path.exists(os.path.join(FOLDER, ".claude", "commands")))
    check("exactly the expected commands", have == sorted(EXPECTED), have)
    subs = subcommands()
    check("tracker_tool subcommands found", {"import-feed", "summary", "report", "unsent"} <= subs, sorted(subs))
    module04 = open(os.path.join(FOLDER, "4 - Recruiter Follow-up Email.txt"), encoding="utf-8").read()
    for name in have:
        text = read(name)
        check(f"/{name} is not a built-in command", name not in BUILT_IN)
        check(f"/{name} name is lowercase letters, digits and dashes", re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) is not None)
        fm = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        check(f"/{name} has front matter", fm is not None)
        if fm:
            check(f"/{name} has a description", re.search(r"^description: \S.{10,}", fm.group(1), re.M) is not None, fm.group(1))
        for ref in re.findall(r"`([^`]+\.(?:txt|md|py))`", text):  # files named in backticks
            ref = re.sub(r"^python3? ", "", ref)  # a command to run: check the script it names
            if ref in ("tracker_path.txt", "feed_path.txt"):  # each candidate's own files, made by setup and get-jobs
                continue
            check(f"/{name}: {ref} exists", os.path.exists(os.path.join(FOLDER, ref)), ref)
        for tool in re.findall(r"Tools/([a-z_]+\.py)", text):
            where = TOOLS
            if tool == "dice_apply.py":  # the one script of the sibling folder (Dice auto-apply) that /connect runs
                check(f"/{name}: names ../dice-auto-apply with it", "../dice-auto-apply" in text)
                where = os.path.join(os.path.dirname(FOLDER), "dice-auto-apply", "Tools")
            check(f"/{name}: Tools/{tool} exists", os.path.isfile(os.path.join(where, tool)), tool)
        for sub in re.findall(r"tracker_tool\.py ([a-z][a-z-]+)", text):
            check(f"/{name}: tracker_tool.py {sub} exists", sub in subs, sub)
        for sec in re.findall(r"Section (10[A-C])", text):
            check(f"/{name}: Module 04 Section {sec} exists", re.search(r"^" + sec + r"\. ", module04, re.M) is not None, sec)
        for other in re.findall(r"(?<![\w/.])/([a-z][a-z0-9-]+)\b", text):
            if other in ("hr",):  # "$/hr" style text is not a command
                continue
            check(f"/{name} mentions /{other}, which exists", other in EXPECTED, other)


# Writes Claude may run without asking (approved 2026-11-25): each tool protects the tracker or file itself
# (status only forward, first dates kept, no Job ID added twice, no file overwritten except the resume being rendered).
SAFE_WRITES = {"tracker_tool.py": {"set"}, "resume_render.py": {"render"},
               "resume_path.py": {"path", "reuse", "list", "evidence set", "sync"},
               # the profile file follows the portal (pull); save runs only after the candidate's yes in chat, as every skill requires
               "profile_tool.py": {"pull", "save"}}
# Always ask, even in auto mode: the candidate's decisions and one-time changes.
MUST_ASK = ["tracker_tool.py " + s + " *" for s in ("edit", "call", "skip", "reopen", "prune-excluded", "add-columns", "extend-ranges")] \
    + ["tracker_tool.py set *--confirmed-closed*", "setup_check.py *--fix*"]
# The one-time upload of the profile file, and replacing a file that differs from the portal's with no record of a pull.
# first-move takes no argument: the exact form is listed too, so the bare command asks whatever " *" is taken to match.
MUST_ASK += ["profile_tool.py first-move *", "profile_tool.py first-move", "profile_tool.py pull *--replace*"]
# Never by Claude, even when asked (owner's rule, 2026-12-02): only the candidate marks APPLIED / FOLLOW-UP, in the tracker viewer, after
# applying; EMAIL DRAFTED and its date come only from a Gmail draft Module 04 created (tracker_tool set checks it). The viewer runs edit
# itself, not through Claude, so these rules do not touch it.
MUST_DENY = ["tracker_tool.py edit *" + p + "*" for p in ("Pipeline Status=APPLIED", "Pipeline Status=EMAIL DRAFTED",
                                                        "Applied Date=", "Email Drafted Date=")]
READS = {"tracker_tool.py": {"get", "list", "related", "followups", "drafted-notes", "summary", "report", "unsent", "reply-check", "skipped",
                             "check-contacts", "next-id", "last-run", "recheck-list"},
         "setup_check.py": {""}, "profile_check.py": {""}, "resume_check.py": {""}, "email_check.py": {"brief", "check", "batch"},
         "resume_render.py": {"templates"}, "resume_path.py": {"categories", "find", "evidence get", "evidence list"}}


def test_settings():
    """.claude/settings.json: Claude runs the read-only scripts, the approved safe writes and the skills without asking; every
    other write is not allowed, and the candidate's decisions (edit, skip, reopen...) always ask."""
    import json
    p = json.load(open(os.path.join(FOLDER, ".claude", "settings.json"), encoding="utf-8"))["permissions"]
    subs = subcommands()
    for rule in p["allow"]:
        m = re.fullmatch(r"(?:Bash|PowerShell)\(python3? Tools[/\\]([a-z_]+\.py)(?: ([a-z-]+(?: [a-z]+)?))? \*\)", rule)
        s = re.fullmatch(r"Skill\(([a-z-]+)(?: \*)?\)", rule)
        check(f"allow rule has a known form: {rule}", bool(m or s), rule)
        if m:
            script, sub = m.group(1), m.group(2) or ""
            check(f"{rule}: Tools/{script} exists", os.path.isfile(os.path.join(TOOLS, script)), script)
            check(f"{rule}: a read or an approved safe write", sub in READS.get(script, set()) | SAFE_WRITES.get(script, set()), sub)
            if script == "tracker_tool.py":
                check(f"{rule}: tracker_tool.py {sub} exists", sub in subs, sub)
        if s:
            check(f"{rule}: skill exists", s.group(1) in EXPECTED, s.group(1))
    # Bash rules do not cover Claude Code's PowerShell tool (the default on Windows): PowerShell has the same rules, with both
    # path separators.
    for shell, seps in (("Bash", "/"), ("PowerShell", "/\\")):
        for sep in seps:
            for py in ("python", "python3"):
                for script, names in list(READS.items()) + list(SAFE_WRITES.items()):
                    for sub in names:
                        rule = f"{shell}({py} Tools{sep}{script}{' ' + sub if sub else ''} *)"
                        check(f"{rule} is allowed", rule in p["allow"])
                for r in MUST_ASK:
                    rule = f"{shell}({py} Tools{sep}{r})"
                    check(f"{rule} asks", rule in p.get("ask", []))
    check("every skill is allowed", all(f"Skill({n})" in p["allow"] for n in EXPECTED))
    want_deny = {f"{shell}({py} Tools{sep}{r})" for shell, seps in (("Bash", "/"), ("PowerShell", "/\\")) for sep in seps
                 for py in ("python", "python3") for r in MUST_DENY}
    check("exactly the candidate-only changes are denied to Claude", set(p.get("deny", [])) == want_deny,
          sorted(set(p.get("deny", [])) ^ want_deny))


def test_profile_texts():
    """The Candidate Profile is changed only on the portal: the skills and prompts pull it before reading it, save every section
    they change, and send hand edits to the Marketing profile page. The module prompts themselves are unchanged."""
    doc = lambda *parts: open(os.path.join(FOLDER, *parts), encoding="utf-8").read()
    for name in ("call-prep", "build-resume", "email-draft", "email-follow-up"):
        check(f"/{name} pulls the profile first", "Tools/profile_tool.py pull" in read(name))
    sk = read("check-setup")
    check("/check-setup pulls and offers first-move before it can stop", 0 <= sk.find("Tools/profile_tool.py pull") < sk.find("2. COMPUTER")
          and 0 <= sk.find("first-move") < sk.find("2. COMPUTER") and sk.find("Tools/profile_tool.py pull") < sk.find("profile_check.py"))
    check("/check-setup saves a missing Employer of Record section", 'save --section "4. MY EMPLOYER OF RECORD"' in sk)
    check("the batch run pulls once, in the main session", "Tools/profile_tool.py pull" in doc("Run Notes", "BATCH_RUN.md"))
    check("the batch helper never pulls", "profile_tool" not in doc(".claude", "agents", "resume-helper.md"))
    check("CLAUDE.md: pull before reading, save after any change", "profile_tool.py pull" in doc("CLAUDE.md") and "profile_tool.py save" in doc("CLAUDE.md"))
    check("0b pulls first and ends with first-move", "profile_tool.py pull" in doc("0b - Profile.txt") and "first-move" in doc("0b - Profile.txt"))
    check("setup moves the profile after connecting", "first-move" in doc("0 - Setup.txt"))
    for parts in (("README.md",), ("Resume Templates", "README.md")):
        check(f"{parts[-1]} sends hand edits to Marketing profile", "Marketing profile" in doc(*parts))
    rule = doc("CLAUDE.md")
    check("CLAUDE.md: a file that differs is settled with pull --replace and the backup, not with save alone",
          "pull --replace" in rule and "Profile backups" in rule and "show me the difference" not in rule)
    for name in ("call-prep", "build-resume", "email-draft", "email-follow-up", "check-setup"):
        check(f"/{name} sends a file that differs to the CLAUDE.md rule", "`CLAUDE.md`" in read(name) and "let me choose" not in read(name))
    # A refused save: a profile changed on the portal is pulled first (the same save would be refused every time).
    check("CLAUDE.md: Not saved because the profile was changed means pull, and the edit comes back from the backup",
          "If `save` says Not saved because the profile was changed, run `pull` (my edit is kept in `Profile backups`) and bring "
          "my lines back as above; for any other Not saved, or a `save` line that names something to do, show me the line and fix "
          "what it names." in rule)
    check("/check-setup sends a refused save to the CLAUDE.md rule, and no longer says to save again",
          'If save answers "Not saved", or its line names something to do, follow the rule for that line in `CLAUDE.md`'
          in read("check-setup") and "run save again" not in read("check-setup"))
    check("0b's RULES send a refused save to the CLAUDE.md rule",
          "If save says Not saved, or its line names something to do, follow the rule for that line in CLAUDE.md."
          in doc("0b - Profile.txt")[doc("0b - Profile.txt").find("RULES"):])
    for name in ("call-prep", "build-resume", "email-draft", "email-follow-up"):
        check(f"/{name} stops on a pull that changed nothing and names something to do",
              "If it says nothing was sent or changed and names something else to do (more than one profile file here, the file "
              "is open or cannot be read, this folder cannot be written to), show me the line and stop" in read(name))
    check("the batch run stops on the same pull lines, before any helper is launched",
          "If it says nothing was sent or changed and names something else to do (more than one profile file here, the file is open "
          "or cannot be read, this folder cannot be written to), show the candidate the line and stop; a line that says the local "
          "file is used, or that there is no profile on the candidate's portal yet, does not stop the run. Helpers never run it."
          in doc("Run Notes", "BATCH_RUN.md"))
    b = doc("0b - Profile.txt")
    check("0b asks about a profile started on the page before it builds a new one", "Is your profile already on your portal (started on its Marketing profile page, or uploaded from another computer)?" in b
          and b.find("Is your profile already on your portal") < b.find("you will create") and "Did you start your profile" not in b)
    check("0b fills in a profile started on the page and saves its sections", "fill only" in b and b.find("fill only") < b.find("2. RESUME"))
    # Inside setup the detour connects only: 0b's own pull must be the one that creates the file, and a file created by any
    # pull of this conversation is filled in; neither branch may end setup.
    created, before, asked = b.find("If the pull just created it"), b.find("If there was one before"), b.find("Is your profile already on your portal")
    check("0b: created by a pull, then already here, then the question, then a new file",
          0 <= created < before < asked < b.find("you will create"))
    check("0b fills a file that a pull earlier in this conversation created",
          created < b.find("a pull earlier in this conversation created it") < b.find("fill only") < before)
    detour = b[asked:b.find("you will create")]
    check("0b's setup detour connects without setup's pull, then starts step 1 again",
          "not its pull" in detour and 0 <= detour.find("not its pull") < detour.find("start this step again"))
    check("0b: an existing profile inside setup returns to setup's next step", "go back to the setup step that comes next"
          in b[before:asked])
    check("0b sends the upload of a not-connected candidate to /check-setup", "/check-setup after /connect" in b)
    check("/profile does not refuse a profile started on the page", "Marketing profile page" in read("profile"))
    check("setup handles a file that differs after connecting", "CLAUDE.md" in doc("0 - Setup.txt"))
    check("README.md lists the profile tool", "`Tools/profile_tool.py`" in doc("README.md"))
    for parts in (("2 - Vendor Call Assistant.txt",), ("3 - Resume Generator.txt",), ("4 - Recruiter Follow-up Email.txt",)):
        check(f"{parts[0]} is unchanged", "profile_tool" not in doc(*parts))


# The one hook: the workflow updates itself when a session starts. One entry, because Claude Code runs an event's hooks in
# parallel and two would update at the same time; python runs only when python3 is missing (or is the Microsoft Store stub).
HOOKS = {"SessionStart": [{"matcher": "startup", "hooks": [
    {"type": "command", "command": "python3 Tools/self_update.py 2>/dev/null || python Tools/self_update.py", "timeout": 30}]}]}


def test_settings_hook():
    """.claude/settings.json: exactly one hook, at the start of a new session (not on resume, clear or compact)."""
    import json
    s = json.load(open(os.path.join(FOLDER, ".claude", "settings.json"), encoding="utf-8"))
    check("the session-start hook is exactly the update hook, and no other event has one", s.get("hooks") == HOOKS, s.get("hooks"))


def _step(text, n):
    """The text of numbered step <n> of a skill ("" when there is none)."""
    m = re.search(r"^%d\. (.*?)(?=^%d\. |\Z)" % (n, n + 1), text, re.M | re.S)
    return m.group(1) if m else ""


def test_check_setup_quiet_groups():
    """/check-setup's list leaves out a group with nothing to do: no "up to date" or "everything is fine" lines."""
    check("/check-setup leaves out groups with nothing to do", "leave out a group with nothing to do" in _step(read("check-setup"), 1))


def test_check_setup_updates():
    """/check-setup: says when a copy does not update itself and sends a changed file to the person who onboarded the
    candidate. A copy follows main and updates itself, so there is no switch step any more."""
    text = read("check-setup")
    one, two = _step(text, 1), _step(text, 2)
    stop = re.search(r"[^.]*\bstop\b", one)
    check("step 1 says 'not a git clone' before the sentence that stops", stop is not None and "not a git clone" in one[:stop.start()], one)
    check("step 1 groups an Updates line", "Updates" in one, one)
    for phrase in ("waiting", "person who onboarded"):
        check(f"step 2 holds '{phrase}'", phrase in two, two)
    check("/check-setup no longer names self_update.py switch", "self_update.py switch" not in text)
    check("/check-setup has no step 6", _step(text, 6) == "" and _step(text, 5) != "", text[-300:])
    for bad in ("git reset", "git checkout", "git stash"):
        check(f"/check-setup never names {bad}", bad not in text)


def test_no_switch_permission():
    """The switch command is gone: settings.json allows it nowhere."""
    with open(os.path.join(FOLDER, ".claude", "settings.json"), encoding="utf-8") as f:
        check("settings.json names no self_update.py switch", "self_update.py switch" not in f.read())


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
