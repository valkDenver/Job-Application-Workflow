# NOTE: guard_writable(), save_atomic(), header_map()/need() and the RANK list are copies from application-workflow/Tools/tracker_tool.py,
# kept with Dice's own messages (design section 5). If the tracker's columns, status values or Excel-lock handling change there, make the
# same change here (tests/test_contract.py checks the template). The tracker itself is read and written through application-workflow's
# storage layer, Tools/tracker_store.py (migration Phase 1), so this code runs unchanged on the workbook and on the database.
"""This flow's only reader and writer of the Master Job Tracker (design section 11).

Reading: read_jobs() returns every Master Tracker row as a dict (read-only, nothing printed).
Writing: outcomes are queued in pending_tracker.jsonl the moment they happen; flush() writes the whole queue in ONE load and save,
restarts if someone else saved the file in between, never moves Pipeline Status backwards, never overwrites a status the user set,
reads every written cell back, and removes from the queue only what was written.
"""
import datetime as dt
import os
import shutil
import tempfile
import time
import uuid
import sys
from pathlib import Path

from dice_apply_common import Refused, append_jsonl, norm, read_jsonl, text, today, write_jsonl

AW_TOOLS = Path(__file__).resolve().parents[2] / "application-workflow" / "Tools"
if str(AW_TOOLS) not in sys.path:
    sys.path.append(str(AW_TOOLS))  # appended, so Dice's own modules win any name clash
import tracker_store  # noqa: E402

PLATFORM = None  # platform_client, or a stand-in in tests (migration Phase 3: database mode)
PLATFORM_BATCH = 200  # items per request to the platform (it takes at most 500); a long queue goes in parts


def platform():
    """platform_client when the candidate's switch says database mode (the tracker is on the platform), else None."""
    global PLATFORM
    if PLATFORM is None:
        import platform_client
        PLATFORM = platform_client
    return PLATFORM if PLATFORM.backend() == "db" else None


def not_connected():
    """True when the candidate's tools are not connected to their portal (no Excel mode for candidates since the Excel retirement,
    step 1). TRACKER_BACKEND=excel (tests, the owner's tools) is not "not connected"."""
    platform()  # loads the client (or the tests' stand-in)
    return PLATFORM.backend() == "none"


def _refuse_unconnected():
    """Refused with the plain line when not connected, so no path can fall through to a workbook. platform_client is imported
    here, not at the top: the service runs this file alone (it never calls read_jobs or flush)."""
    if not_connected():
        import platform_client
        raise Refused(platform_client.NOT_CONNECTED)

MASTER = "Master Tracker"
RANK = {"FOUND": 0, "REVIEW": 0, "SELECTED": 1, "SHORTLIST": 1, "RESUME NEEDED": 4,
        "RESUME CREATED": 5, "EMAIL DRAFTED": 6, "APPLIED": 7, "CLOSED": 9}  # SKIPPED is handled separately
USER_FINAL = {"APPLIED", "FOLLOW-UP", "CLOSED", "SKIPPED"}
COLUMNS = ["Job ID", "Priority", "Source Portal", "Run Timestamp", "Job Title", "Company", "Staffing Company", "Job URL",
           "Recruiter Name", "Recruiter Email", "Pipeline Status", "Resume Filename", "Resume Path", "Applied Date", "Notes",
           "Date Found", "Email Drafted Date"]
REQUIRED = ["Job ID", "Source Portal", "Job URL", "Pipeline Status", "Resume Filename", "Resume Path", "Applied Date", "Notes"]
QUEUE = "pending_tracker.jsonl"
IS_WIN = os.name == "nt"


def header_map(row):
    return {norm(h): i for i, h in enumerate(row) if norm(h)}


def need(hm, name):
    i = hm.get(norm(name))
    if i is None:
        raise Refused(f'The "{MASTER}" sheet has no "{name}" column.')
    return i


class _Dice:
    """Turns the storage layer's refusals into Dice's own (the message is the same)."""

    def __enter__(self):
        return self

    def __exit__(self, kind, err, tb):
        if isinstance(err, tracker_store.Refused):
            raise Refused(str(err)) from err
        return False


def is_workbook(path):
    return not str(path).startswith(tracker_store.DB_PREFIX)


# ---------- reading ----------
def read_jobs(path):
    """All Master Tracker rows that have a Job ID, as dicts keyed by the COLUMNS names ('' when a column is missing).
    Database mode: read from the platform (path is not used)."""
    _refuse_unconnected()
    client = platform()
    if client is not None:
        try:
            head, rows = client.table()
        except client.PlatformError as e:
            raise Refused(str(e)) from None
        return _jobs_from(head, iter(rows))
    if is_workbook(path) and not os.path.exists(path):
        raise Refused(f"Tracker not found: {path}")
    with _Dice():
        st = tracker_store.open_store(str(path), source="dice-auto-apply")
        try:
            try:
                head, it = st.table(MASTER)
            except tracker_store.Refused:
                if not st.has_sheet(MASTER):
                    raise
                head, it = (), iter(())  # an empty sheet: Dice's own "no Job ID column" refusal below
            return _jobs_from(head, it)
        finally:
            st.close()


def _jobs_from(head, it):
    hm = header_map(head)
    for c in REQUIRED:
        need(hm, c)
    idx = {c: hm.get(norm(c)) for c in COLUMNS}
    jobs = []
    for n, r in enumerate(it, start=2):
        g = lambda c: text(r[idx[c]]) if idx[c] is not None and idx[c] < len(r) else ""
        if not g("Job ID").upper().startswith("JOB-"):
            continue
        j = {c: g(c) for c in COLUMNS}
        j["Job ID"] = j["Job ID"].upper()
        j["_row"] = n
        jobs.append(j)
    return jobs


# ---------- the queue ----------
def queue_path(rt):
    return Path(rt) / QUEUE


def queue_add(rt, job_id, kind, note, applied_date=None, resume_path=None, resume_filename=None, guid=None):
    """kind: 'applied' (status -> APPLIED), or 'note' (a dated Notes line only)."""
    item = {"id": uuid.uuid4().hex, "job": job_id, "kind": kind, "note": note, "applied_date": applied_date,
            "resume_path": resume_path, "resume_filename": resume_filename, "guid": guid, "queued": today()}
    append_jsonl(queue_path(rt), item)
    return item


def queue_items(rt):
    return read_jsonl(queue_path(rt))


def queued_applied_jobs(rt):
    return {i["job"] for i in queue_items(rt) if i.get("kind") == "applied"}


def _queue_remove(rt, ids):
    keep = [i for i in read_jsonl(queue_path(rt)) if i.get("id") not in ids]  # re-read: a round may have appended meanwhile
    write_jsonl(queue_path(rt), keep)


# ---------- writing ----------
def guard_writable(path):
    if not os.path.exists(path):
        raise Refused(f"Tracker not found: {path}")
    lock = os.path.join(os.path.dirname(os.path.abspath(path)), "~$" + os.path.basename(path))
    if not os.path.exists(lock):
        return
    if IS_WIN:
        # Excel keeps the workbook itself locked while it is open; a lock file left behind by a crash does not.
        try:
            with open(path, "r+b"):
                pass
        except OSError:
            raise Refused("The tracker is open in Excel. Close it and the updates will be written.")
        return
    raise Refused("The tracker looks open in Excel (found " + os.path.basename(lock) + "). Close it and the updates will be written.")


def save_atomic(wb, path):
    """Save as an edit of the same file, so Google Drive for desktop syncs a new version of it.

    Replacing the file with a renamed copy made Drive see a delete (the old tracker went to the
    owner's trash) and a new file. So the workbook is built in the system temp folder, outside
    the synced folder, and its bytes are then written into the existing tracker.
    """
    fd, tmp = tempfile.mkstemp(suffix=".xlsx", prefix="trk_")
    os.close(fd)
    try:
        wb.save(tmp)
        with open(tmp, "rb") as f:
            data = f.read()
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    try:
        # A missing tracker is created; an existing one is edited, never replaced.
        target = open(path, "r+b") if os.path.exists(path) else open(path, "xb")
    except PermissionError:
        os.remove(tmp)
        raise Refused("Could not write the tracker (is it open in Excel?).")
    except OSError:
        os.remove(tmp)
        raise
    with target:
        for attempt in (1, 2):
            try:
                target.seek(0)
                target.write(data)
                target.truncate()
                target.flush()
                os.fsync(target.fileno())
                break
            except OSError:
                if attempt == 2:
                    raise Refused("Writing the tracker stopped partway, so it may be damaged. The complete new copy is kept at "
                                  + tmp + ": copy it over " + str(path) + " (or restore the previous version from Google Drive).")
    os.remove(tmp)


def backup_once_a_day(path, rt):
    mark = Path(rt) / f".backup_{today()}"
    if mark.exists():
        return None
    src = Path(path)
    dest_dir = src.parent / "Backups"
    dest_dir.mkdir(exist_ok=True)
    dest = dest_dir / f"{src.stem} - {dt.datetime.now().strftime('%Y-%m-%d_%H%M%S')}.xlsx"
    shutil.copy2(src, dest)
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text(str(dest), encoding="utf-8")
    return dest


def _apply(st, hm, row, item, report):
    """Apply one queued item to one row of the open tracker st (tracker_store). Returns {column: expected value} for the read-back check."""
    def get(name):
        need(hm, name)
        return st.get(row, name)

    def set_if_empty(name, v):
        if v and norm(name) in hm and not text(get(name)):
            st.set(row, name, v)
            written[name] = v

    written, notes, jid = {}, [], item["job"]
    cur = text(get("Pipeline Status")).upper()
    if item["kind"] == "applied":
        if cur in USER_FINAL:
            if cur != "APPLIED":
                report.append(f"{jid} TRACKER_CHANGED: status is {cur}, kept")
        else:
            st.set(row, "Pipeline Status", "APPLIED")
            written["Pipeline Status"] = "APPLIED"
        set_if_empty("Applied Date", item.get("applied_date") or item.get("queued") or today())  # the submit day, not the write day
        set_if_empty("Resume Path", item.get("resume_path"))
        set_if_empty("Resume Filename", item.get("resume_filename"))
    if item.get("note"):
        line = f"{item.get('queued') or today()}: {item['note']}"
        if item["kind"] == "applied" and "Pipeline Status" in written:
            line += f" Pipeline Status set to APPLIED by dice-auto-apply (was {cur or 'blank'})."
        notes.append(line)
    for line in notes:
        if line in text(get("Notes")):
            continue  # the same line is never written twice (a flush retried after a crash)
        st.append_note(row, line)
    return written


def flush(path, rt, tries=3):
    """Write every queued item in one load and save. Returns (written_count, report_lines). Raises Refused when it cannot write.
    The tracker is opened through tracker_store: a workbook (Dice's own lock check and in-place save) or the database. Database mode
    (the tracker is on the platform): the items go to the platform, which applies these same rules (write_items); the queue keeps
    everything the platform does not confirm."""
    _refuse_unconnected()
    items = queue_items(rt)
    if not items:
        return 0, []
    client = platform()
    if client is not None:
        written, report = 0, []
        for k in range(0, len(items), PLATFORM_BATCH):  # each part leaves the queue once the platform confirms it
            part = items[k:k + PLATFORM_BATCH]
            try:
                got = client.dice(part)
            except client.PlatformError as e:
                raise Refused(str(e) + (f" ({written} update(s) were written before this.)" if written else "")) from None
            ours = {i["id"] for i in part}
            done = [i for i in got.get("done") or [] if i in ours]
            dropped = [i for i in got.get("dropped") or [] if i in ours]
            _queue_remove(rt, set(done) | set(dropped))
            written += len(done)
            report += list(got.get("report") or [])
        return written, report
    done, dropped, report = write_items(
        lambda: tracker_store.open_store(str(path), write=True, guard=lambda p: guard_writable(p),
                                         saver=lambda wb, p: save_atomic(wb, p), source="dice-auto-apply"),
        items, tries, before_save=(lambda: backup_once_a_day(path, rt)) if is_workbook(path) else None)
    _queue_remove(rt, set(done) | set(dropped))
    return len(done), report


def write_items(open_store, items, tries=3, before_save=None):
    """Dice's rules for a batch of queued items on one tracker: one load, apply each item (_apply), save, read every written cell back;
    starts again when someone else saved in between. open_store() opens the tracker for writing. Returns (done ids, dropped ids, report
    lines); Refused when it cannot write. The platform runs this too, for a candidate in database mode."""
    last_err = None
    for _ in range(tries):
        with _Dice():
            st = open_store()
            try:
                hm = header_map(st.columns(MASTER))
                need(hm, "Job ID")
                rows = {text(vals[hm["job id"]] if hm["job id"] < len(vals) else None).upper(): r for r, vals in st.rows(MASTER)}
                report, checks, done, dropped = [], [], [], []
                for it in items:
                    row = rows.get(it["job"].upper())
                    if row is None:
                        report.append(f"{it['job']} is no longer in the tracker; its update was dropped")
                        dropped.append(it["id"])
                        continue
                    checks.append((row, _apply(st, hm, row, it, report)))
                    done.append(it["id"])
                if st.changed_since_open():
                    last_err = "the tracker was saved by someone else while updating; trying again"
                    time.sleep(1)
                    continue  # someone saved in between: throw this load away and start again
                if before_save is not None:
                    before_save()
                try:
                    st.save()
                except tracker_store.Conflict:  # the database: a job changed since it was read; nothing was written
                    last_err = "the tracker was changed by someone else while updating; trying again"
                    time.sleep(1)
                    continue
                got_rows = st.saved_rows([row for row, _ in checks])
                for row, written in checks:
                    got = got_rows.get(row, ())
                    for name, v in written.items():
                        i = need(hm, name)
                        if text(got[i] if i < len(got) else None) != text(v):
                            raise Refused(f"Read-back check failed for row {row} ({name}). The queue was kept; check the file.")
            finally:
                st.close()
        return done, dropped, report
    raise Refused(last_err or "Could not write the tracker.")


def try_flush(path, rt):
    """Quiet flush used before plan/status/report: returns a short message, never raises."""
    if not queue_items(rt):
        return ""
    try:
        n, _ = flush(path, rt)
        return f"Wrote {n} waiting tracker update(s)."
    except Refused as e:
        return f"{len(queue_items(rt))} tracker update(s) waiting: {e}"
    except Exception as e:  # a damaged or unreadable workbook must not break status/report
        return f"{len(queue_items(rt))} tracker update(s) waiting: {type(e).__name__}"
