"""Checks that this computer is ready for the workflow (Modules 02-04), one OK or FIX line per item, like Dice's doctor.

Usage (from the application-workflow folder; python3 on a Mac):
  python Tools/setup_check.py [--tracker <file.xlsx>] [--profile <file.txt>] [--fix]
  python Tools/setup_check.py --connect      read the setup text from the clipboard, test it, keep it in the system's credential store,
                                             switch to database mode; prints CONNECTED: ... or REFUSED: <reason> (exit 2); never the secret
  python Tools/setup_check.py --disconnect   delete the kept connection (platform.json is left alone); prints DISCONNECTED

Checks:
  Python 3.9 or later
  the packages in requirements.txt (openpyxl, python-docx)
  the page-fit engine for three-page resumes: Microsoft Word on Windows, LibreOffice on a Mac or Linux
  the tracker (--tracker, else the one saved in tracker_path.txt): opens, has the Master Tracker and JD Store sheets,
    is not the TEMPLATE or TestSample file nor a job feed or the publisher's tracker, and has no EXAMPLE rows left; and it is in
    Google Drive (required: it is shared with valktech.den@gmail.com as Viewer; the sharing itself cannot be checked from here)
  the Candidate Profile (--profile, else the one "Candidate Profile - <name>.txt" in this folder): ready for the first resume or
    email (profile_check.py's resume level: personal details, employers and their dates, no template text left)
  the Resumes folder (Documents/Job Application Workflow/Resumes) can be written to

Without --fix it changes nothing. --fix only:
  installs the missing packages from requirements.txt with this Python (pip; --user on a Mac or Linux outside a virtual environment)
  saves --tracker in tracker_path.txt when that tracker passes its check (the tracker viewer and Dice read it from there)
  in database mode (platform.json): writes "platform" in tracker_path.txt (the candidate commands and Dice need the file; the
    tools ignore its content there)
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


def check_tracker(path):
    """'' when the tracker is usable, else what is wrong and how to fix it."""
    if not os.path.isfile(path):
        return "file not found"
    base = os.path.basename(path)
    if any(w.lower() in base.lower() for w in NOT_MINE):
        return "this is the TEMPLATE or TestSample file; copy the template and rename it Master Job Tracker - <your name>.xlsx"
    if re.search(r"\b(SHARED|LIVE)\b|^Job Feed - ", base):
        return "this is a job feed or the publisher's tracker, not your own; add its jobs to your own tracker with tracker_tool.py import-feed"
    try:
        import openpyxl
    except ImportError:
        return "openpyxl is not installed (see above)"
    try:
        wb = openpyxl.load_workbook(path, read_only=True)
    except Exception as e:  # noqa: BLE001
        return "cannot open it (%s); close it in Excel and try again" % type(e).__name__
    try:
        for s in ("Master Tracker", "JD Store"):
            if s not in wb.sheetnames:
                return 'no "%s" sheet; start from Master Job Tracker - TEMPLATE.xlsx' % s
        left = [ws.title for ws in wb.worksheets if ws.title in ("Master Tracker", "JD Store", "Excluded Jobs")
                and any(r and str(r[0] or "").strip().upper() == "EXAMPLE" for r in ws.iter_rows(min_row=2, max_row=50, values_only=True))]
        if left:
            return "EXAMPLE rows left on %s; delete them (a missed one shows up as a fake job in the viewer), or make a fresh tracker with tracker_tool.py init" % ", ".join(left)
        sys.path.insert(0, HERE)
        import tracker_tool
        fixes = []  # older than the template: what is missing, and the command that brings it up to date
        ws = wb["Master Tracker"]
        heads = [c for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())]
        cols = tracker_tool.missing_template_columns(heads)
        if cols:
            fixes.append("it lacks the template's column(s) %s; close it in Excel and run: %s Tools/tracker_tool.py add-columns \"%s\""
                         % (", ".join(cols), PY, path))
        hm = tracker_tool.header_map(heads)
        st = hm.get(tracker_tool.norm("Pipeline Status"))
        retired = {}
        if st is not None:
            for r in ws.iter_rows(min_row=2, values_only=True):
                v = str(r[st] or "").strip().upper() if st < len(r) else ""
                if v in tracker_tool.RETIRED_STATUSES:
                    retired[v] = retired.get(v, 0) + 1
        old = {what for _, what in tracker_tool.old_dashboard_rows(wb)}
        if retired and not old:  # the Dashboard was updated, but jobs are still in a retired status
            fixes.append("%s job(s) are still in a retired status (%s); close it in Excel and run: %s Tools/tracker_tool.py extend-ranges \"%s\""
                         % (sum(retired.values()), ", ".join(sorted(retired)), PY, path))
        if old:
            why = []
            if old & {"applied", "excluded"}:
                why.append("its Dashboard is out of date (Applied shrinks when a job moves to FOLLOW-UP)")
            if old & {"calls", "recruiter_calls"}:
                why.append("it still has the retired CALL READY and VENDOR CALLED statuses (the update moves any job still in them "
                           "back to REVIEW with a note, removes them from the status list, and turns those Dashboard rows into vendor "
                           "call counts; calls are now logged with Log a vendor call)")
            if "waiting" in old:
                why.append("it still has the retired FOLLOW-UP status (the update moves any job in it to APPLIED, removes it from the "
                           "status list, and turns the Dashboard's Follow-Up Required row into Waiting for a reply; follow-ups are "
                           "tracked in Notes)")
            fixes.append("%s; close it in Excel and run: %s Tools/tracker_tool.py extend-ranges \"%s\"" % ("; and ".join(why), PY, path))
        return " | ".join(fixes)
    finally:
        wb.close()


SHARE_WITH = "valktech.den@gmail.com"  # the candidate's tracker is shared with this address as Viewer (onboarding requirement)


def in_google_drive(path):
    """True when the file sits in a Google Drive for desktop folder: a "My Drive" or "Shared drives" folder in its path (G:\\My Drive\\...,
    ~/Library/CloudStorage/GoogleDrive-<account>/My Drive/...), or a GoogleDrive-<account> / "Google Drive" folder."""
    parts = [p.lower() for p in re.split(r"[\\/]+", os.path.abspath(path)) if p]
    return any(p in ("my drive", "shared drives", "google drive") or p.startswith("googledrive") for p in parts)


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
PLATFORM_TRACKER = "platform"  # tracker_path.txt in database mode: the skills and Dice need the file; the tools ignore its content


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

    client = platform()
    tracker = a.tracker or saved_tracker()
    if client.backend() == "db":  # database mode: the tracker is on the platform; the workbook is no longer used
        try:
            me = client.me()
            r.line(True, "tracker: on the platform, as %s (database mode)" % me.get("candidate"), "")
        except client.PlatformError as e:
            r.line(False, "tracker on the platform (database mode)", str(e))
        else:
            before = saved_tracker()
            if before != PLATFORM_TRACKER and a.fix:
                with open(TRACKER_TXT, "w", encoding="utf-8") as f:
                    f.write(PLATFORM_TRACKER + "\n")
                if before:
                    print("     %s is no longer used (your tracker is on the platform); you keep it as a copy" % before)
                before = PLATFORM_TRACKER
            r.line(before == PLATFORM_TRACKER, "tracker_path.txt: %s" % PLATFORM_TRACKER,
                   "it must say %s in database mode (your commands read it): %s Tools/setup_check.py --fix" % (PLATFORM_TRACKER, PY))
    elif not tracker:
        r.line(False, "tracker", "create it with: %s Tools/tracker_tool.py init --name \"<your name>\"  (or, for a tracker you already have: "
                                 "%s Tools/setup_check.py --tracker \"<that file>\" --fix)" % (PY, PY))
    else:
        tracker = os.path.abspath(tracker)
        problem = check_tracker(tracker)
        r.line(not problem, "tracker: %s" % tracker, problem)
        if not problem and a.tracker and a.fix and os.path.normcase(saved_tracker() or "") != os.path.normcase(tracker):
            with open(TRACKER_TXT, "w", encoding="utf-8") as f:
                f.write(tracker + "\n")
            print("     saved in tracker_path.txt")
        elif not problem and a.tracker and os.path.normcase(saved_tracker() or "") != os.path.normcase(tracker):
            print("     not saved in tracker_path.txt yet (add --fix to save it)")
        if os.path.isfile(tracker):
            r.line(in_google_drive(tracker), "tracker is in Google Drive (shared with %s as Viewer, so your progress is followed)" % SHARE_WITH,
                   "required: move it into your Google Drive folder (Google Drive for desktop), for example \"<My Drive>/Job Application "
                   "Workflow/\", then run %s Tools/setup_check.py --tracker \"<new location>\" --fix and share it with %s as Viewer"
                   % (PY, SHARE_WITH))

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
