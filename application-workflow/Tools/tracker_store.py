"""Where a Master Job Tracker is kept (migration Phase 1): every read and write that tracker_tool.py and Dice's tracker_io.py make goes
through one interface, with one implementation per kind of storage. The commands, their rules and their printed text stay in those
tools; this file only knows sheets, rows, cells and Notes.

  open_store(target)              a tracker for reading; open_store(target, write=True) for a command that changes it
  target                          a workbook path (Excel, the default and what every candidate uses today), or "db:<candidate>"
                                  for that candidate's tracker in the database (tracker_store_db.py)

The interface (every implementation):
  label                           the tracker's name for printed text (the workbook's file name)
  has_sheet(sheet)                Master Tracker, JD Store, Excluded Jobs
  table(sheet, job=None)          (header row, iterator of row tuples in header order): the read commands' view of a sheet. job is a
                                  hint that only that job's rows are needed (the database reads just those; a workbook gives every
                                  row); the caller filters either way
  columns(sheet)                  the header row, as it is now (with the columns added in this session)
  rows(sheet)                     [(row key, row tuple)] for a command that changes rows; keys are what get/set/delete_rows take
  find(job_id)                    the Master Tracker row key of a job (the first one, Job ID compared in capitals), or None
  get(key, column) / set(key, column, value, link=KEEP)
                                  one cell by column name; link sets or clears the cell's hyperlink (Resume Path)
  append_note(key, line)          adds a line to Notes after a blank line; Notes are only ever added to
  ensure_column(name, width)      (column number, added?): adds a missing Master Tracker column at the end
  append_rows(sheet, rows)        adds rows (dicts by column name) after the last job (import-feed)
  delete_rows(sheet, keys)        removes rows (prune-excluded)
  save()                          writes every change at once; nothing is written before
  saved_row(key) / saved_table(sheet)
                                  the saved state, for the read-back checks after save()
  saved_rows(keys)                several saved rows at once: {key: row tuple}
  changed_since_open()            True when someone else saved the tracker after a store opened it for writing (Excel; the database
                                  refuses such a save per job instead)
  unchanged_since(epoch, job_id)  False when the tracker (Excel: the file; database: that job, exactly, until the save) changed after that time
  load_state(name) / save_state(name, value)
                                  small helper state kept next to the tracker (unsent --rotate's send-check list)
  workbook                        Excel only: the open workbook, for the upkeep only a workbook has (dropdowns, formulas, Dashboard);
                                  None elsewhere
  close()

Excel-only behaviour stays here, in ExcelStore: Excel's lock file ("open in Excel" refusal), the in-place save Google Drive needs, the
"saved by someone else" time check, header styles, filters, dropdown lists, Dashboard formulas and the Read Me.
"""
import json, os, re, tempfile
from copy import copy

import openpyxl
from openpyxl.worksheet.cell_range import MultiCellRange

MASTER, JDS, EXCL = "Master Tracker", "JD Store", "Excluded Jobs"
KEEP = object()  # set(..., link=KEEP): leave the cell's hyperlink as it is


class Refused(Exception):
    pass


class Conflict(Refused):
    """save() refused because a job changed after this store read it (the database's per-job version check); nothing was written.
    .current: {column: value} of that job as it is now."""

    def __init__(self, msg, current=None):
        super().__init__(msg)
        self.current = current or {}


_OPEN = []  # read-only workbooks keep the file open until closed; close them all when a command ends (a long-running helper would otherwise block later saves)


def track(wb):
    _OPEN.append(wb)
    return wb


def close_all():
    while _OPEN:
        try:
            _OPEN.pop().close()
        except Exception:
            pass


def norm(h):
    return re.sub(r"\s+", " ", str(h or "")).strip().lower()


def text(v):
    import datetime as _dt
    if v is None:
        return ""
    if isinstance(v, (_dt.datetime, _dt.date)):
        return v.strftime("%Y-%m-%d")
    return str(v).strip()


def header_map(row):
    return {norm(h): i for i, h in enumerate(row) if norm(h)}


def need(hm, name, sheet):
    i = hm.get(norm(name))
    if i is None:
        raise Refused(f'The "{sheet}" sheet has no "{name}" column.')
    return i


def job_no(v):
    m = re.match(r"^JOB-(\d+)$", text(v), re.I)
    return int(m.group(1)) if m else None


def open_store(target, write=False, guard=None, saver=None, reader=None, source="tracker_tool"):
    """The tracker at target. write=True: for a command that changes it (Excel: refused while the workbook is open in Excel). guard and
    saver replace the Excel lock check and save (Dice keeps its own messages); reader replaces the read-only open (tracker_tool passes
    its open_read, which the publisher's status page replaces to cache parsed workbooks); source names the writer in the database's
    change log."""
    if str(target).startswith(DB_PREFIX):
        import tracker_store_db
        return tracker_store_db.DbStore(str(target)[len(DB_PREFIX):], write=write, source=source)
    return ExcelStore(target, write=write, guard=guard, saver=saver, reader=reader)


DB_PREFIX = "db:"  # "db:<candidate>": that candidate's tracker in the database TRACKER_DATABASE_URL names (tracker_store_db.py)


# ---------- Excel ----------
def guard_writable(path):
    if not os.path.exists(path):
        raise Refused(f"File not found: {path}")
    lock = os.path.join(os.path.dirname(os.path.abspath(path)), "~$" + os.path.basename(path))
    if not os.path.exists(lock):
        return
    if os.name == "nt":
        # Excel keeps the workbook itself locked while it is open; a lock file left behind by a crash does not.
        try:
            with open(path, "r+b"):
                pass
        except OSError:
            raise Refused("The workbook is open in Excel (" + os.path.basename(lock) + " exists and the file is locked). Save and close it, then run this again. Nothing was changed.")
        return  # stale lock file: the workbook is not open anywhere
    raise Refused("The workbook looks open in Excel (found " + os.path.basename(lock) + "). Save and close it, then run this again. If Excel is not open, delete that ~$ file. Nothing was changed.")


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
        # A new tracker (tracker init) is created here; an existing one is edited, never replaced.
        target = open(path, "r+b") if os.path.exists(path) else open(path, "xb")
    except PermissionError:
        os.remove(tmp)
        raise Refused("Could not write the workbook (is it open in Excel?). Nothing was changed.")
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
                    raise Refused("Writing the workbook stopped partway, so it may be damaged. The complete new copy is kept at "
                                  + tmp + ": copy it over " + path + " (or restore the previous version from Google Drive).")
    os.remove(tmp)


def ensure_column(ws, name, width):
    """Column number (1-based) of a column; adds it in the first empty header cell if it is missing."""
    hm = header_map([c.value for c in ws[1]])
    if norm(name) in hm:
        return hm[norm(name)] + 1, False
    col = 1
    while ws.cell(1, col).value not in (None, ""):
        col += 1
    cell, left = ws.cell(1, col), ws.cell(1, col - 1)
    cell.value = name
    if not cell.has_style or cell.fill.fill_type is None:  # copy the header look from its left neighbour
        cell.font, cell.fill, cell.alignment, cell.border = copy(left.font), copy(left.fill), copy(left.alignment), copy(left.border)
    letter = cell.column_letter
    ws.column_dimensions[letter].width = width
    ref = ws.auto_filter.ref
    m = re.match(r"^([A-Z]{1,3}\d+):([A-Z]{1,3})(\d+)$", str(ref or ""))
    if m:
        from openpyxl.utils import column_index_from_string
        if column_index_from_string(m.group(2)) < col:
            ws.auto_filter.ref = f"{m.group(1)}:{letter}{m.group(3)}"
    return col, True


def _last_job_row(ws, idc):
    """Last row (1-based) whose Job ID cell is filled; 1 when there are no data rows (formatted empty rows do not count)."""
    last = 1
    for r in range(2, ws.max_row + 1):
        if text(ws.cell(r, idc).value):
            last = r
    return last


class ExcelStore:
    """A tracker workbook. Reading opens it read-only with the values Excel last calculated; writing opens it with its formulas (so
    every formula is kept), refuses while it is open in Excel, and save() rewrites the file in place."""
    kind = "excel"

    def __init__(self, path, write=False, guard=None, saver=None, reader=None):
        self.path, self.label, self.write = path, os.path.basename(path), write
        self._saver, self._reader = saver or save_atomic, reader
        self._hm, self._wb, self._mine = {}, None, []  # _mine: the read-only workbooks this store opened (close() closes them)
        if write:
            (guard or guard_writable)(path)
            self._opened = os.path.getmtime(path)  # the file's time before it is read: changed_since_open() compares it
        elif not os.path.exists(path):
            raise Refused(f"File not found: {path}")

    @property
    def wb(self):
        """Loaded on first use, so a command that refuses its arguments never reads the workbook."""
        if self._wb is None:
            if self.write:
                self._wb = openpyxl.load_workbook(self.path)  # formula mode on purpose: keeps every formula
            elif self._reader:
                self._wb = self._reader(self.path)  # the caller's open (it closes it)
            else:
                self._wb = self._own(openpyxl.load_workbook(self.path, read_only=True, data_only=True))
        return self._wb

    def _own(self, wb):
        """A read-only workbook this store opened: closed by close(), or by close_all() when the command ends."""
        self._mine.append(track(wb))
        return wb

    @property
    def workbook(self):
        return self.wb

    # reading
    def has_sheet(self, name):
        return name in self.wb.sheetnames

    def _ws(self, name):
        if name not in self.wb.sheetnames:
            raise Refused(f'The workbook has no "{name}" sheet.')
        return self.wb[name]

    def table(self, name, job=None):
        ws = self._ws(name)
        it = ws.iter_rows(values_only=True)
        try:
            head = next(it)
        except StopIteration:
            raise Refused(f'The "{ws.title}" sheet is empty.')
        return head, it

    def columns(self, name=MASTER):
        return [c.value for c in self._ws(name)[1]]

    def _map(self, name):
        if name not in self._hm:
            self._hm[name] = header_map(self.columns(name))
        return self._hm[name]

    def rows(self, name=MASTER):
        ws = self._ws(name)
        return [(r, vals) for r, vals in enumerate(ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=ws.max_column, values_only=True), 2)]

    def find(self, job, name=MASTER):
        ws = self._ws(name)
        idc = need(self._map(name), "Job ID", name) + 1
        want = text(job).upper()
        return next((x for x in range(2, ws.max_row + 1) if text(ws.cell(x, idc).value).upper() == want), None)

    def get(self, key, col, name=MASTER):
        return self._ws(name).cell(key, need(self._map(name), col, name) + 1).value

    # writing
    def set(self, key, col, value, link=KEEP, name=MASTER):
        c = self._ws(name).cell(key, need(self._map(name), col, name) + 1)
        c.value = value
        if link is not KEEP:
            c.hyperlink = link

    def append_note(self, key, line):
        old = text(self.get(key, "Notes"))
        self.set(key, "Notes", (old + "\n\n" if old else "") + line)

    def ensure_column(self, col_name, width):
        self._hm.pop(MASTER, None)
        return ensure_column(self._ws(MASTER), col_name, width)

    def append_rows(self, name, rows):
        """Adds rows after the last row with a Job ID, each cell styled like that row's. Master Tracker: an empty value is left blank and
        a Job URL keeps its link. Returns how many were added."""
        ws = self._ws(name)
        hm = header_map(self.columns(name))
        idc = need(hm, "Job ID", name) + 1
        row = _last_job_row(ws, idc)
        style = {c: copy(ws.cell(row, c)._style) for c in range(1, ws.max_column + 1)} if row >= 2 else {}
        for vals in rows:
            row += 1
            for h, v in vals.items():
                if norm(h) not in hm:
                    continue
                c = ws.cell(row, hm[norm(h)] + 1)
                if hm[norm(h)] + 1 in style:
                    c._style = copy(style[hm[norm(h)] + 1])
                if name == MASTER:
                    c.value = v if v not in ("",) else None
                    if norm(h) == norm("Job URL") and isinstance(v, str) and re.match(r"^https?://", v.strip(), re.I):
                        c.hyperlink = v.strip()
                else:
                    c.value = v
        return len(rows)

    def delete_rows(self, name, keys):
        ws = self._ws(name)
        blocks, start, prev = [], None, None
        for x in sorted(keys):
            if start is None:
                start = prev = x
            elif x == prev + 1:
                prev = x
            else:
                blocks.append((start, prev - start + 1))
                start = prev = x
        if start is not None:
            blocks.append((start, prev - start + 1))
        for first, count in reversed(blocks):  # bottom-up so earlier row numbers stay valid
            ws.delete_rows(first, count)

    def save(self):
        self._saver(self.wb, self.path)
        self._opened = os.path.getmtime(self.path)  # its own save is not someone else's

    def saved_row(self, key, name=MASTER):
        chk = self._own(openpyxl.load_workbook(self.path, read_only=True, data_only=False))
        return next(chk[name].iter_rows(min_row=key, max_row=key, values_only=True))

    def saved_rows(self, keys, name=MASTER):
        """{key: row tuple} of the saved workbook, read once (Dice checks a whole batch)."""
        chk = self._own(openpyxl.load_workbook(self.path, read_only=True, data_only=False))
        want, got = set(keys), {}
        for r, vals in enumerate(chk[name].iter_rows(values_only=True), 1):
            if r in want:
                got[r] = vals
        return {k: got.get(k, ()) for k in keys}

    def changed_since_open(self):
        """True when someone saved the workbook after this store opened it for writing (Dice then starts again)."""
        return abs(os.path.getmtime(self.path) - self._opened) > 0.001

    def saved_table(self, name=MASTER):
        chk = self._own(openpyxl.load_workbook(self.path, read_only=True))
        it = chk[name].iter_rows(values_only=True)
        return next(it, ()), it

    def unchanged_since(self, epoch, job=None):
        return abs(os.path.getmtime(self.path) - epoch) <= 1.0

    def _state_path(self, name):
        return os.path.splitext(self.path)[0] + f".{name}.json"

    def load_state(self, name):
        try:
            with open(self._state_path(name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def save_state(self, name, value):
        try:
            # Written in place (not a renamed .tmp copy): Google Drive for desktop sends a replaced file to the trash.
            with open(self._state_path(name), "w", encoding="utf-8") as f:
                json.dump(value, f, indent=0, sort_keys=True)
        except OSError:
            pass  # a read-only folder: the helper starts from nothing next time, nothing else changes

    def close(self):
        """Closes what this store opened: its workbook and the read-back copies (a read-only workbook keeps the file open until closed).
        A workbook a reader gave is the reader's to close."""
        books = list(self._mine) + ([self._wb] if self._wb is not None and self.write else [])
        for wb in books:
            try:
                wb.close()
            except Exception:
                pass
            if wb in _OPEN:
                _OPEN.remove(wb)
        self._mine = []

    # Excel-only upkeep (extend-ranges): the parts of a tracker that only a workbook has
    def upkeep_dashboard(self, end):
        return update_dashboard(self.wb, end)

    def upkeep_lists_and_ranges(self, end):
        return retire_status_lists(self.wb) + extend_ranges(self.wb, end)

    def upkeep_check(self, end):
        chk = openpyxl.load_workbook(self.path)
        return [ws.title for ws in chk if ws.auto_filter.ref and _grow(ws.auto_filter.ref, end)]


# ---------- Excel-only: Dashboard formulas, dropdown lists, Read Me, filter and formula ranges ----------
RETIRED_STATUS_NAMES = ("CALL READY", "VENDOR CALLED", "FOLLOW-UP")  # tracker_tool.RETIRED_STATUSES: they leave the dropdowns
SENT_COL, REPLY_COL = "Email Sent Date", "Reply Date"
OLD_APPLIED = re.compile(r'^=COUNTIFS\(.+,"APPLIED"\)$')  # counted only the jobs whose status is still APPLIED
OLD_EXCLUDED_LABEL = "Excluded Jobs (last 14 days)"
CALLS_LABEL, RECRUITER_CALLS_LABEL = "Jobs with a vendor call", "Calls started by the recruiter"
WAITING_LABEL = "Waiting for a reply"


def applied_formula(wb, end=100000):
    """Dashboard 'Applied': every job with an Applied Date, plus APPLIED or FOLLOW-UP jobs without one (the rule Dice uses), so it
    never shrinks when a job moves on. Columns are found by header name."""
    from openpyxl.utils import get_column_letter as col
    hm = header_map([c.value for c in wb[MASTER][1]]) if MASTER in wb.sheetnames else {}
    idc, st, ad = (col(hm.get(norm(h), d) + 1) for h, d in (("Job ID", 0), ("Pipeline Status", 16), ("Applied Date", 20)))
    rng = lambda c: f"'{MASTER}'!${c}$2:${c}${end}"
    base = f'{rng(idc)},"JOB-*"'
    return (f'=COUNTIFS({base},{rng(ad)},"<>")+COUNTIFS({base},{rng(ad)},"",{rng(st)},"APPLIED")'
            f'+COUNTIFS({base},{rng(ad)},"",{rng(st)},"FOLLOW-UP")')


def skipped_formula(wb, end=100000):
    from openpyxl.utils import get_column_letter as col
    hm = header_map([c.value for c in wb[MASTER][1]]) if MASTER in wb.sheetnames else {}
    idc, st = (col(hm.get(norm(h), d) + 1) for h, d in (("Job ID", 0), ("Pipeline Status", 16)))
    return f"=COUNTIFS('{MASTER}'!${idc}$2:${idc}${end},\"JOB-*\",'{MASTER}'!${st}$2:${st}${end},\"SKIPPED\")"


def calls_formula(wb, end=100000, recruiter=False):
    """Dashboard: jobs with a Vendor Call Date, or jobs whose Notes log a call the recruiter started."""
    from openpyxl.utils import get_column_letter as col
    hm = header_map([c.value for c in wb[MASTER][1]]) if MASTER in wb.sheetnames else {}
    idc, vc, nc = (col(hm.get(norm(h), d) + 1) for h, d in (("Job ID", 0), ("Vendor Call Date", 17), ("Notes", 22)))
    rng = lambda c: f"'{MASTER}'!${c}$2:${c}${end}"
    if recruiter:
        return f'=COUNTIFS({rng(idc)},"JOB-*",{rng(nc)},"*Vendor call (recruiter called)*")'
    return f'=COUNTIFS({rng(idc)},"JOB-*",{rng(vc)},"<>")'


def waiting_formula(wb, end=100000):
    """Dashboard: jobs whose first email was sent (Email Sent Date) and that have no Reply Date, not SKIPPED or CLOSED. Adds the two
    columns when they are missing, so the formula always covers them (follow-ups due themselves need Notes: tracker_tool followups)."""
    from openpyxl.utils import get_column_letter as col
    ws = wb[MASTER]
    sc, rc = ensure_column(ws, SENT_COL, 18)[0], ensure_column(ws, REPLY_COL, 18)[0]
    hm = header_map([c.value for c in ws[1]])
    idc, st = (col(hm.get(norm(h), d) + 1) for h, d in (("Job ID", 0), ("Pipeline Status", 16)))
    rng = lambda c: f"'{MASTER}'!${c}$2:${c}${end}"
    return (f'=COUNTIFS({rng(idc)},"JOB-*",{rng(col(sc))},"<>",{rng(col(rc))},"",{rng(st)},"<>SKIPPED",{rng(st)},"<>CLOSED")')


def old_dashboard_rows(wb):
    """[(row, what)] of Dashboard rows that still have the old Applied formula, the old Excluded Jobs row or the retired call-status rows."""
    if "Dashboard" not in wb.sheetnames:
        return []
    found = []
    for r, vals in enumerate(wb["Dashboard"].iter_rows(max_col=2, values_only=True), 1):  # works in read-only mode too
        label, f = text(vals[0] if vals else None), (vals[1] if vals and len(vals) > 1 else None)
        if label == "Applied" and isinstance(f, str) and OLD_APPLIED.match(f.replace(" ", "")) and "Applied Date" not in f:
            found.append((r, "applied"))
        elif label == OLD_EXCLUDED_LABEL:
            found.append((r, "excluded"))
        elif label in ("Call Ready", "Vendor Called"):
            found.append((r, "calls" if label == "Call Ready" else "recruiter_calls"))
        elif label == "Follow-Up Required":
            found.append((r, "waiting"))
    return found


def update_dashboard(wb, end=100000):
    """Replaces the old Applied formula and the old Excluded Jobs row (always 0 in a candidate's tracker) with Skipped. Returns
    what changed."""
    done = []
    for r, what in old_dashboard_rows(wb):
        ws = wb["Dashboard"]
        if what == "applied":
            ws.cell(r, 2).value = applied_formula(wb, end)
            done.append("Dashboard: Applied now counts every job with an Applied Date (and APPLIED or FOLLOW-UP ones without one)")
        elif what == "waiting":
            ws.cell(r, 1).value = WAITING_LABEL
            ws.cell(r, 2).value = waiting_formula(wb, end)
            done.append(f'Dashboard: "Follow-Up Required" (the retired FOLLOW-UP status) replaced by "{WAITING_LABEL}"')
        elif what in ("calls", "recruiter_calls"):
            ws.cell(r, 1).value = CALLS_LABEL if what == "calls" else RECRUITER_CALLS_LABEL
            ws.cell(r, 2).value = calls_formula(wb, end, recruiter=what == "recruiter_calls")
            done.append(f'Dashboard: "{"Call Ready" if what == "calls" else "Vendor Called"}" row replaced by '
                        f'"{CALLS_LABEL if what == "calls" else RECRUITER_CALLS_LABEL}"')
        else:
            ws.cell(r, 1).value = "Skipped"
            ws.cell(r, 2).value = skipped_formula(wb, end)
            done.append(f'Dashboard: "{OLD_EXCLUDED_LABEL}" (always 0 in your tracker) replaced by Skipped')
    return done


def retire_status_lists(wb):
    """The retired statuses leave the status dropdowns and the Read Me (tracker_tool moves the rows). Returns what changed."""
    done = []
    for ws in wb:
        if ws.data_validations:
            for dv in ws.data_validations.dataValidation:
                f1 = dv.formula1 or ""
                if any(x in f1 for x in RETIRED_STATUS_NAMES):
                    items = [x for x in f1.strip('"').split(",") if x.strip().upper() not in RETIRED_STATUS_NAMES]
                    dv.formula1 = '"' + ",".join(items) + '"'
                    done.append(f"{ws.title}: status dropdown without the retired statuses")
    if "Read Me" in wb.sheetnames:
        for row in wb["Read Me"].iter_rows():
            for c in row:
                v = c.value
                if isinstance(v, str) and "CALL READY > VENDOR CALLED > " in v:
                    v = c.value = v.replace("CALL READY > VENDOR CALLED > ", "") + " Vendor calls are logged with Log a vendor call, not as a status."
                    done.append("Read Me: status list updated")
                if isinstance(v, str) and "APPLIED > FOLLOW-UP > " in v:
                    c.value = v.replace("APPLIED > FOLLOW-UP > ", "APPLIED > ") + " Follow-ups are recorded in Notes, not as a status."
                    done.append("Read Me: FOLLOW-UP removed from the status list")
    return done


def _grow(ref, n):
    # "A1:AC1000" -> "A1:AC100000" (only when the end row is below n)
    m = re.match(r"^([A-Z]{1,3}\d+):([A-Z]{1,3})(\d+)$", str(ref))
    if m and int(m.group(3)) < n:
        return f"{m.group(1)}:{m.group(2)}{n}"
    return None


def extend_ranges(wb, n):
    """Raise the end row of filters, dropdown lists and formula ranges below row n to n. Returns what changed."""
    done = []
    for ws in wb:
        if ws.auto_filter.ref:
            new = _grow(ws.auto_filter.ref, n)
            if new:
                done.append(f"{ws.title}: filter {ws.auto_filter.ref} -> {new}")
                ws.auto_filter.ref = new
        if ws.data_validations:
            for dv in ws.data_validations.dataValidation:
                refs, changed = [], False
                for rng in str(dv.sqref).split():
                    new = _grow(rng, n)
                    refs.append(new or rng)
                    changed = changed or bool(new)
                if changed:
                    done.append(f"{ws.title}: dropdown {dv.sqref} -> {' '.join(refs)}")
                    dv.sqref = MultiCellRange(" ".join(refs))
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if isinstance(v, str) and v.startswith("="):
                    nv = re.sub(r"(:\$[A-Z]{1,3}\$)(\d+)", lambda m: m.group(1) + str(n) if 1000 <= int(m.group(2)) < n else m.group(0), v)
                    if nv != v:
                        c.value = nv
                        done.append(f"{ws.title}!{c.coordinate}: formula range extended")
    return done
