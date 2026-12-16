"""Portal-only candidate texts (Excel retirement, step 1): nothing a candidate reads, and no message the candidate-side tools print,
still tells them to close Excel, import a feed, share a tracker on Google Drive, use the local viewer or "database mode". Exceptions
are listed below by file and exact text, each with its reason. Reads files only.

  python Tools/tests/test_portal_only_texts.py      prints "all tests passed"
"""
import ast, glob, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
APP = os.path.dirname(TOOLS)
ROOT = os.path.dirname(APP)
DICE = os.path.join(ROOT, "dice-auto-apply")

FAIL = []

BANNED = ["close it in excel", "close the tracker in excel", "close your tracker in excel", "close excel", "excel open",
          "open in excel", "type into the workbook", "import-feed", "/get-jobs", "tracker_tool.py init", "<tracker file>",
          "master job tracker file", "start tracker viewer", "the tracker viewer", "drag your master job tracker", "next to your tracker", "move your tracker", "feed_path", "google drive", "database mode"]
SHARED_ON_DRIVE = re.compile(r"shared with[^.\n]{0,80}drive|drive[^.\n]{0,80}shared with", re.I)
REAL_ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@(?!example\.(com|org|net)\b)[A-Za-z0-9-]+\.[A-Za-z.]{2,}")

# (file relative to the repository, exact text): the reason it may stay
ALLOWED = {
    ("application-workflow/Tools/setup_check.py", "google drive"): "connect()'s first-connect refusal 'is Google Drive running?' (decision 3)",
    ("application-workflow/.claude/skills/connect/SKILL.md", "google drive"): "step 3's first-connect branch: 'start Google Drive' (decision 3)",
    ("application-workflow/Tools/tracker_server.py", "open in excel"): "the strings of a file removed in step 3 (it only refuses now)",
    ("application-workflow/Tools/tracker_server.py", "the tracker viewer"): "the strings of a file removed in step 3 (it only refuses now)",
    ("application-workflow/README.md", "start tracker viewer"): "the file table names the retired launchers (Start Tracker Viewer.bat "
                                                              "and .command) as retired, until they are removed",
}


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


def documents():
    files = [os.path.join(ROOT, "README.md"), os.path.join(ROOT, "CLAUDE.md"), os.path.join(APP, "README.md"),
             os.path.join(APP, "CLAUDE.md"), os.path.join(APP, "0 - Setup.txt"), os.path.join(APP, "2 - Vendor Call Assistant.txt"),
             os.path.join(APP, "3 - Resume Generator.txt"), os.path.join(APP, "4 - Recruiter Follow-up Email.txt"),
             os.path.join(APP, "Run Notes", "BATCH_RUN.md"), os.path.join(APP, ".claude", "settings.json"),
             os.path.join(DICE, "README.md"), os.path.join(DICE, "5 - Dice Auto Apply.txt"),
             os.path.join(APP, "Start Tracker Viewer.bat"), os.path.join(APP, "Start Tracker Viewer.command")]
    files += sorted(glob.glob(os.path.join(APP, ".claude", "skills", "*", "SKILL.md")))
    for f in files:
        yield f, open(f, encoding="utf-8").read()


def tool_strings():
    """The string literals of the candidate-side tools (what they print, their --help text)."""
    for f in (os.path.join(TOOLS, n) for n in ("platform_client.py", "setup_check.py", "resume_path.py", "tracker_server.py")):
        yield f, _strings(f)
    yield os.path.join(DICE, "Tools", "dice_apply.py"), _strings(os.path.join(DICE, "Tools", "dice_apply.py"))


def _strings(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    return "\n".join(n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str))


def rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def findings(path, text):
    low = text.lower()
    found = [b for b in BANNED if b in low]
    if SHARED_ON_DRIVE.search(text):
        found.append("shared with ... drive")
    found += ["a real address: " + m.group(0) for m in REAL_ADDRESS.finditer(text)]
    return [f for f in found if (rel(path), f) not in ALLOWED]


def test_documents_are_portal_only():
    for path, text in documents():
        check(f"{rel(path)}: no Excel-era instruction", not findings(path, text), findings(path, text))


def test_tool_messages_are_portal_only():
    for path, text in tool_strings():
        check(f"{rel(path)}: no Excel-era message", not findings(path, text), findings(path, text))


def test_launchers_only_point_to_the_portal():
    """The old Start Tracker Viewer launchers (removed in step 3) never start the helper or rewrite tracker_path.txt."""
    for name in ("Start Tracker Viewer.bat", "Start Tracker Viewer.command"):
        t = open(os.path.join(APP, name), encoding="utf-8").read()
        check(f"{name}: points to the portal", "portal" in t.lower(), t)
        check(f"{name}: never writes tracker_path.txt or starts the helper", ">\"tracker_path.txt\"" not in t
              and "> tracker_path.txt" not in t and "tracker_server.py" not in t, t)


def test_no_get_jobs_skill():
    check("the get-jobs skill is gone", not os.path.exists(os.path.join(APP, ".claude", "skills", "get-jobs")))


def test_exceptions_still_needed():
    """An exception whose text is gone from its file is stale: remove it."""
    texts = {rel(p): t.lower() for p, t in list(documents()) + list(tool_strings())}
    for (f, phrase), why in ALLOWED.items():
        check(f"exception still needed: {f} / {phrase} ({why})", phrase in texts.get(f, ""), f)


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
