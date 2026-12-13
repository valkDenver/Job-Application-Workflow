"""Checks that this computer is ready for the workflow (Modules 02-04), one OK or FIX line per item, like Dice's doctor.

Usage (from the application-workflow folder; python3 on a Mac):
  python Tools/setup_check.py [--profile <file.txt>] [--fix]
  python Tools/setup_check.py --connect [--tracker <file.xlsx>]
                                             read the setup text from the clipboard, test it, keep it in the system's credential store,
                                             connect the tools to the portal; prints CONNECTED: ... or REFUSED: <reason> (exit 2); never
                                             the secret. --tracker: where the Excel tracker is, for a first connect's check that it did
                                             not change after the owner's import
  python Tools/setup_check.py --disconnect   delete the kept connection (platform.json is left alone); prints DISCONNECTED

Checks:
  Python 3.9 or later
  the packages in requirements.txt (openpyxl, python-docx)
  the page-fit engine for three-page resumes: Microsoft Word on Windows, LibreOffice on a Mac or Linux
  workflow updates (self_update.py's state, without a fetch): on when this copy follows the release branch; a FIX line when it
    follows main (type /check-setup) or when a file of the workflow was changed; a copy that is not a git clone is OK
  the tracker: connected to your portal (it answers as you), and tracker_path.txt says "platform" (the skills and Dice read it);
    not connected: a FIX line, type /connect
  the Candidate Profile (--profile, else the one "Candidate Profile - <name>.txt" in this folder): ready for the first resume or
    email (profile_check.py's resume level: personal details, employers and their dates, no template text left)
  the Resumes folder (Documents/Job Application Workflow/Resumes) can be written to

Without --fix it changes nothing. --fix only:
  installs the missing packages from requirements.txt with this Python (pip; --user on a Mac or Linux outside a virtual environment)
  when connected: writes "platform" in tracker_path.txt (the candidate commands and Dice need the file; the tools ignore its
    content)
Exit code 0 = all OK, 1 = something to fix.
"""
import argparse, glob, hashlib, importlib, importlib.util, json, os, re, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.dirname(HERE)
REQUIREMENTS = os.path.join(FOLDER, "requirements.txt")
TRACKER_TXT = os.path.join(FOLDER, "tracker_path.txt")
IMPORT_NAME = {"python-docx": "docx"}  # pip name -> import name, where they differ
NOT_MINE = ("TEMPLATE", "TestSample")
PY = "python3" if sys.platform == "darwin" else "python"


class Report:
    def __init__(self):
        self.problems = 0

    def line(self, ok, what, fix=""):
        if not ok:
            self.problems += 1
        print(("OK   " if ok else "FIX  ") + what + (("  ->  " + fix) if fix and not ok else ""))


def requirements():
    """[(pip name, pinned version or None)] from requirements.txt."""
    out = []
    try:
        for ln in open(REQUIREMENTS, encoding="utf-8"):
            ln = ln.split("#")[0].strip()
            if ln:
                name, _, ver = ln.partition("==")
                out.append((name.strip(), ver.strip() or None))
    except OSError:
        pass
    return out


def missing_packages():
    importlib.invalidate_caches()
    return [n for n, _ in requirements() if importlib.util.find_spec(IMPORT_NAME.get(n, n)) is None]


def install_requirements():
    cmd = [sys.executable, "-m", "pip", "install", "-r", REQUIREMENTS]
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    if not sys.platform.startswith("win") and not in_venv:
        cmd.append("--user")
    print("Installing: " + " ".join(cmd[2:]))
    return subprocess.run(cmd).returncode == 0


def layout_engine():
    """(found, what) for the engine resume_render.py uses to fit resumes to three pages."""
    if sys.platform.startswith("win"):  # resume_render.py uses Word on Windows, never LibreOffice
        try:
            import winreg
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"))
            return True, "Microsoft Word"
        except OSError:
            return False, "Microsoft Word"
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe and os.path.exists("/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        exe = "/Applications/LibreOffice.app/Contents/MacOS/soffice"
    return bool(exe), "LibreOffice"


def saved_tracker():
    try:
        return open(TRACKER_TXT, encoding="utf-8-sig").read().strip().strip('"') or None
    except OSError:
        return None


def find_profile(given):
    """(path or None, problem)."""
    if given:
        return (given, "") if os.path.isfile(given) else (None, "file not found: %s" % given)
    mine = [p for p in glob.glob(os.path.join(FOLDER, "Candidate Profile - *.txt"))
            if not any(w.lower() in os.path.basename(p).lower() for w in NOT_MINE)]
    if not mine:
        return None, "none yet; copy Candidate Profile - TEMPLATE.txt to Candidate Profile - <your name>.txt and fill it in"
    if len(mine) > 1:
        return None, "more than one (%s); give the one to use with --profile" % ", ".join(os.path.basename(p) for p in mine)
    return mine[0], ""


def resumes_folder():
    """(ok, folder, note)."""
    sys.path.insert(0, HERE)
    try:
        import resume_path
        root = resume_path.resumes_root()
    except Exception:  # noqa: BLE001
        root = os.path.join(os.path.expanduser("~"), "Documents", "Job Application Workflow", "Resumes")
    if os.path.isdir(root):
        return os.access(root, os.W_OK), root, ""
    p = root
    while p and not os.path.isdir(p):
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    return os.access(p, os.W_OK), root, " (created with your first resume)"


PLATFORM = None  # platform_client, or a stand-in in tests (migration Phase 3: database mode)
PLATFORM_TRACKER = "platform"  # tracker_path.txt when connected: the skills and Dice need the file; the tools ignore its content


def platform():
    global PLATFORM
    if PLATFORM is None:
        sys.path.insert(0, HERE)
        import platform_client
        PLATFORM = platform_client
    return PLATFORM


CONNECT = None  # platform_connect, or a stand-in in tests (clipboard, credential store, setup parser)
ENV_NAMES = ("PLATFORM_URL", "PLATFORM_CLIENT_ID", "PLATFORM_CLIENT_SECRET")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def connect_module():
    global CONNECT
    if CONNECT is None:
        sys.path.insert(0, HERE)
        import platform_connect
        CONNECT = platform_connect
    return CONNECT


def refused(why):
    print("REFUSED: " + why)
    return 2


def refused_clear(pc, why):
    try:
        pc.clipboard_clear()  # the clipboard holds a setup with a live key
    except (OSError, ValueError):
        pass
    return refused(why)


def connect(tracker=None):
    """--connect: clipboard -> parse -> lost-edits guard -> test call (settings passed explicitly, nothing saved yet) -> save. Result
    lines only: never the setup text, the secret or the key."""
    pc = connect_module()
    try:
        conn = pc.parse_setup(pc.clipboard_read())
    except ValueError as e:
        if str(e) == "not supported":
            return refused("Connecting from the clipboard is not supported on this system.")
        return refused("The clipboard does not hold your setup text. Click Connect my tools in the portal, then type /connect again.")
    except OSError:
        return refused("The clipboard could not be read; close what is using it and type /connect again.")
    path = tracker or saved_tracker()
    if conn["imported_sha256"] and (tracker or path != PLATFORM_TRACKER):  # "platform": connected before, nothing to lose
        same = None
        if path and os.path.isfile(path):
            try:
                with open(path, "rb") as f:
                    same = hashlib.sha256(f.read()).hexdigest() == conn["imported_sha256"].lower()
            except OSError:
                same = None
        if same is None:  # the clipboard is kept: the candidate retries with --tracker
            return refused("Your Excel tracker could not be found (is Google Drive running?). Nothing was switched. "
                           "Tell me where your tracker is, then I will try again.")
        if not same:
            return refused_clear(pc, "Your Excel tracker changed after the move. Ask the owner to import it again (before you connect), then type /connect again.")
    env = {"PLATFORM_URL": conn["url"], "PLATFORM_CLIENT_ID": conn["client_id"], "PLATFORM_CLIENT_SECRET": conn["client_secret"],
           "PLATFORM_KEY": conn["key"]}
    client = platform()
    try:
        cols, rows = client.table(env=env)
    except client.PlatformError as e:
        return refused_clear(pc, "%s Click Connect my tools again, then say done." % e)
    found = cols.index("Date Found") if "Date Found" in cols else None
    days = []
    if found is not None:
        for r in rows:
            m = DAY.search(r[found] if found < len(r) else "")
            if m:
                days.append(m.group(0))
        days.sort()
    try:
        pc.store_save(conn)
    except (OSError, ValueError):
        return refused_clear(pc, "The connection could not be saved in this computer's credential store. Nothing was changed.")
    written = []  # (path, previous bytes or None) for what this run wrote, to put back if a later step fails
    for path, text in ((os.path.join(FOLDER, "platform.json"), json.dumps({"tracker_backend": "db", "portal_url": conn["url"]})),
                       (TRACKER_TXT, PLATFORM_TRACKER + "\n")):
        try:
            try:
                with open(path, "rb") as f:
                    before = f.read()
            except FileNotFoundError:
                before = None
            written.append((path, before))  # recorded before the write truncates it, so a failed write is put back too
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError:
            for p, old in reversed(written):
                try:
                    if old is None:
                        os.remove(p)
                    else:
                        with open(p, "wb") as f:
                            f.write(old)
                except OSError:
                    pass
            try:
                pc.store_delete()
            except (OSError, ValueError):
                pass
            return refused_clear(pc, "%s could not be written, so nothing was connected. Check that the folder is not read-only or locked, then type /connect again."
                           % os.path.basename(path))
    try:
        pc.clipboard_clear()
    except (OSError, ValueError):
        pass
    print("CONNECTED: as %s (%d jobs, newest found %s)" % (conn["candidate"], len(rows), days[-1] if days else "none"))
    if all(str(os.environ.get(k) or "").strip() for k in ENV_NAMES):
        print("NOTE: Your older PLATFORM_* settings are no longer used (this connection replaces them); you can remove them.")
    return 0


def disconnect():
    try:
        connect_module().store_delete()
    except ValueError:  # not supported on this system: nothing was ever stored
        pass
    except OSError:
        return refused("The kept connection could not be removed from this computer's credential store. Close what is using it and try again.")
    print("DISCONNECTED")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tracker")
    ap.add_argument("--profile")
    ap.add_argument("--fix", action="store_true")
    ap.add_argument("--connect", action="store_true")
    ap.add_argument("--disconnect", action="store_true")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    if a.connect:
        return connect(a.tracker)
    if a.disconnect:
        return disconnect()
    r = Report()
    print("Checking with %s (Python %s)" % (sys.executable, sys.version.split()[0]))

    r.line(sys.version_info[:2] >= (3, 9), "Python %s" % sys.version.split()[0], "install Python 3.9 or later from python.org (Windows: tick \"Add to PATH\")")

    if not requirements():
        r.line(False, "requirements.txt", "it is missing from the application-workflow folder; get the folder again")
    else:
        miss = missing_packages()
        if miss and a.fix and install_requirements():
            miss = missing_packages()
        names = ", ".join(n for n, _ in requirements())
        r.line(not miss, "packages: " + names if not miss else "packages missing: " + ", ".join(miss),
               "%s Tools/setup_check.py --fix  (or: %s -m pip install -r requirements.txt)" % (PY, PY))

    found, what = layout_engine()
    r.line(found, "%s, to fit resumes onto three pages" % what,
           ("install Microsoft Word" if what == "Microsoft Word" else "install LibreOffice (free) from libreoffice.org")
           + "; without it resumes are still saved, but not fitted to three pages")

    sys.path.insert(0, HERE)
    import self_update
    u = self_update.status_info(self_update.repo_root(FOLDER))
    r.line(u["ok"], u["line"], u["fix"])

    client = platform()
    if a.tracker:
        print("     --tracker is only for /connect (setup_check.py --connect --tracker ...); ignored here")
    if client.backend() == "db":  # connected: the tracker is on the portal
        try:
            me = client.me()
            r.line(True, "tracker: on your portal, as %s" % me.get("candidate"), "")
        except client.PlatformError as e:
            r.line(False, "tracker on your portal", str(e))
        else:
            before = saved_tracker()
            if before != PLATFORM_TRACKER and a.fix:
                with open(TRACKER_TXT, "w", encoding="utf-8") as f:
                    f.write(PLATFORM_TRACKER + "\n")
                if before:
                    print("     %s is no longer used (your tracker is on your portal); you keep it as a copy" % before)
                before = PLATFORM_TRACKER
            r.line(before == PLATFORM_TRACKER, "tracker_path.txt: %s" % PLATFORM_TRACKER,
                   "it must say %s (your commands read it): %s Tools/setup_check.py --fix" % (PLATFORM_TRACKER, PY))
    else:  # portal only: not connected (there is no Excel tracker for candidates)
        r.line(False, "tracker: not connected to your portal", "type /connect (the portal address is in your welcome message)")

    prof, problem = find_profile(a.profile)
    if not prof:
        r.line(False, "Candidate Profile", problem)
    else:
        sys.path.insert(0, HERE)
        import profile_check
        probs = profile_check.check_resume(profile_check.read(prof))
        r.line(not probs, "Candidate Profile: %s" % os.path.basename(prof),
               "%d thing(s) to fill or fix (first: %s); see them all with %s Tools/profile_check.py, or run /check-setup"
               % (len(probs), probs[0] if probs else "", PY))

    ok, root, note = resumes_folder()
    r.line(ok, "Resumes folder: %s%s" % (root, note), "this folder cannot be written to; check its permissions or OneDrive")

    print("All good." if not r.problems else "%d thing(s) to fix." % r.problems)
    return 0 if not r.problems else 1


if __name__ == "__main__":
    sys.exit(main())
