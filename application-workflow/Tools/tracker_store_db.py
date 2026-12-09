"""The database implementation of the tracker storage layer (tracker_store.py, migration Phase 1): a candidate's Master Job Tracker kept
in Postgres (15 or later: it uses UNIQUE NULLS NOT DISTINCT) on the Data model tables, read and written through the same interface as the
Excel workbook, so tracker_tool.py and Dice's tracker_io.py run unchanged on it. Chosen by the target "db:<candidate>"; the database is
the one TRACKER_DATABASE_URL names (a postgresql:// URL; the server sets it, a candidate's own computer never does).

Data model (the migration plan's): each job is stored once (jobs); Priority and Tier Reason are per feed (feed_jobs); what a candidate
does with a job is in their own row (candidate_jobs), created the first time they act on it, with Notes lines (notes) and a change log
(events). A candidate's tracker is every job their feed received since their start, in the order the feed received them, joined to their
own rows: a column the candidate changed shows their value, any other the job's value as the feed gave it.

  python tracker_store_db.py import "<tracker.xlsx>" --candidate <id> [--feed <id>]
                                  copies a workbook tracker into the database (the database must not have that candidate yet)
  python tracker_store_db.py export --candidate <id> "<new.xlsx>"
                                  writes the candidate's tracker as a new workbook (the template's sheets, the candidate's columns
                                  and rows): the way back to Excel; import then export gives the same data, cell for cell
  python tracker_store_db.py compare --candidate <id> "<tracker.xlsx>"
                                  lists every cell where the workbook and the database tracker differ (nothing: they are the same)

A job is shared: the first import (or feed) that brings it in writes its values. A later candidate's workbook that holds the same job
with other values (an edited rate, a custom column, another description) keeps those values in that candidate's own row, so each candidate
reads back exactly their own workbook and nobody else's view changes.

What differs from Excel, on purpose:
  - No lock file and no file time: every change carries the version of the job it was based on, and a save based on an older version
    is refused ("changed by someone else") with nothing written. unchanged_since() asks when that job last changed.
  - Notes are only ever added to: each added line is its own note; a Notes cell imported from a workbook is one note, word for word.
  - Values are text. A workbook's date cell is imported as YYYY-MM-DD (YYYY-MM-DD HH:MM when it has a time); numbers as written.
  - No dropdowns, formulas, Dashboard, Read Me, column widths or cell styles: the upkeep_* methods change nothing.
  - Every change is in the events log: cells (old and new value, never a set to the same value), Notes lines, rows added by import-feed,
    Excluded Jobs rows deleted, columns added.
  - A database error is a refusal with a plain message; a refused save writes nothing.
"""
import contextlib, datetime as _dt, json, os, sys

if os.path.dirname(os.path.abspath(__file__)) not in sys.path:
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from tracker_store import (MASTER, JDS, EXCL, KEEP, Conflict, Refused, norm, text, header_map, need, job_no, track,  # noqa: E402,F401
                           _OPEN)

FEED_FIRST_ID = 1001  # feed Job IDs start here; a candidate's own jobs are below it (tracker_tool.FEED_FIRST_ID)


# Where each Master Tracker column lives (norm(header) -> database column). Columns not listed are kept by name in jobs.extra (as the
# feed gave them) and candidate_jobs.extra (a candidate's own value).
JOB_COLS = {"job id": "job_id", "source portal": "source_portal", "run timestamp": "run_timestamp", "job title": "job_title",
            "company": "company", "staffing company": "staffing_company", "location / work arrangement": "location",
            "hourly rate": "hourly_rate", "rate verified?": "rate_verified", "c2c status": "c2c_status",
            "posted / posting age": "posted_age", "job url": "job_url", "red flags": "red_flags", "applicants": "applicants",
            "date found": "date_found", "seniority": "seniority", "verification notes": "verification_notes",
            "why niche / potentially niche": "why_niche"}
FEED_COLS = {"priority": "priority", "tier reason": "tier_reason"}
# What a candidate does with a job. The job's own value (as the feed gave it) shows until the candidate changes it; recruiter name, email
# and phone are the job's as found, and a candidate's correction stays theirs.
CAND_COLS = {"pipeline status": "pipeline_status", "skip reason": "skip_reason", "vendor call date": "vendor_call_date",
             "resume filename": "resume_filename", "resume path": "resume_path", "resume created date": "resume_created_date",
             "applied date": "applied_date", "follow-up date": "follow_up_date", "email drafted date": "email_drafted_date",
             "email sent date": "email_sent_date", "submitted date": "submitted_date", "reply date": "reply_date",
             "recruiter name": "recruiter_name", "recruiter email": "recruiter_email", "recruiter phone": "recruiter_phone"}
NOTES = "notes"
JD_KNOWN = {"job title": "jd_title", "full job description": "description"}
HIDDEN = "hidden"  # candidate_jobs.jd = {"hidden": "1"}: the job has a shared description, but this candidate's JD Store has none

_JOB_TEXT = list(dict.fromkeys(list(JOB_COLS.values()) + list(CAND_COLS.values())))
SCHEMA = f"""
create table if not exists feeds (id text primary key);
create table if not exists candidates (
    id text primary key,
    name text not null,
    feed text not null references feeds(id),
    since timestamptz,                      -- the feed's jobs from this time on; null: all of them
    tracker_name text not null,             -- the tracker's name in printed text (report)
    master_columns text[] not null,         -- the candidate's Master Tracker columns, in order (an Excel export rebuilds them)
    jd_columns text[] not null,
    excluded_columns text[] not null,
    created_at timestamptz not null default now());
create table if not exists jobs (
    id bigserial primary key,
    owner text references candidates(id),  -- a job a candidate added themselves (below JOB-{FEED_FIRST_ID}); null: a feed job
    {", ".join(f"{c} text" for c in _JOB_TEXT)},
    notes text,                             -- Notes as the feed gave them
    jd_title text,
    description text,
    jd_seq bigint,                          -- JD Store order
    extra jsonb not null default '{{}}',
    jd_extra jsonb not null default '{{}}',
    created_at timestamptz not null default now(),
    unique nulls not distinct (owner, job_id));
create sequence if not exists jd_seq;
create table if not exists feed_jobs (
    feed text not null references feeds(id),
    job bigint not null references jobs(id),
    priority text,
    tier_reason text,
    position bigserial,
    added_at timestamptz not null default now(),
    primary key (feed, job));
create table if not exists candidate_jobs (
    candidate text not null references candidates(id),
    job bigint not null references jobs(id),
    {", ".join(f"{c} text" for c in CAND_COLS.values())},
    extra jsonb not null default '{{}}',     -- the candidate's own value of any other column (a shared job's value they differ on)
    notes_from_job boolean not null default true,  -- false: the candidate's Notes replace the feed's (a workbook import)
    jd jsonb,                               -- the candidate's own JD Store values, or {{"{HIDDEN}": "1"}}; null: the job's
    jd_seq bigint,                          -- the candidate's own JD Store order
    version integer not null default 1,
    updated_at timestamptz not null default now(),
    primary key (candidate, job));
create table if not exists notes (
    id bigserial primary key,
    candidate text not null references candidates(id),
    job bigint not null references jobs(id),
    body text not null,
    source text not null,
    created_at timestamptz not null default now());
create index if not exists notes_by_job on notes (candidate, job, id);
create index if not exists jobs_by_upper_id on jobs (upper(job_id));      -- a job by its Job ID in capitals (find, JD Store rows)
create index if not exists feed_jobs_by_job on feed_jobs (job);           -- which feeds have a job
create table if not exists events (
    id bigserial primary key,
    candidate text not null references candidates(id),
    job bigint references jobs(id),         -- null: a change to the tracker itself (a column added, an Excluded Jobs row deleted)
    field text not null,
    old_value text,
    new_value text,
    source text not null,
    at timestamptz not null default now());
create table if not exists excluded_jobs (
    id bigserial primary key,
    candidate text not null references candidates(id),
    "values" jsonb not null);
create table if not exists candidate_state (
    candidate text not null references candidates(id),
    name text not null,
    value jsonb,
    primary key (candidate, name));
"""


def connect(url=None, timeout=10):
    url = url or os.environ.get("TRACKER_DATABASE_URL")
    if not url:
        raise Refused("TRACKER_DATABASE_URL is not set, so there is no tracker database to use.")
    try:
        import psycopg
    except ImportError:
        raise Refused('The database needs the psycopg package: pip install "psycopg[binary]"')
    try:
        return psycopg.connect(url, autocommit=True, connect_timeout=timeout)  # each save is one explicit transaction
    except psycopg.Error as e:
        raise Refused(f"Could not reach the tracker database ({type(e).__name__}). Nothing was changed.")


@contextlib.contextmanager
def database_errors(doing):
    """A database error becomes a refusal with a plain message (tracker_tool prints it; Dice reports it) instead of a traceback."""
    try:
        yield
    except Refused:
        raise
    except Exception as e:  # psycopg.Error, and psycopg's own errors on a closed connection
        if type(e).__module__.split(".")[0] != "psycopg":
            raise
        first = (str(e).strip().splitlines() or [""])[0][:160]
        raise Refused(f"The tracker database could not {doing} ({type(e).__name__}: {first}). Nothing was changed.") from e


def create_schema(conn):
    with conn.transaction():
        conn.execute(SCHEMA)


def as_text(v):
    """A workbook value as the database keeps it: text, None for an empty cell."""
    if v is None:
        return None
    if isinstance(v, _dt.datetime):
        return v.strftime("%Y-%m-%d %H:%M") if (v.hour, v.minute, v.second) != (0, 0, 0) else v.strftime("%Y-%m-%d")
    if isinstance(v, _dt.date):
        return v.isoformat()
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    return str(v)


def _blank(v):
    return None if v is None or v == "" else v


def _event(conn, candidate, job, field, old, new, source):
    conn.execute("insert into events (candidate, job, field, old_value, new_value, source) values (%s, %s, %s, %s, %s, %s)",
                 (candidate, job, field, as_text(old), as_text(new), source))


_VIEW = f"""
select j.id, j.job_id, fj.priority, fj.tier_reason, j.notes, n.body,
       {", ".join(f"j.{c}" for c in _JOB_TEXT)},
       {", ".join(f"cj.{c}" for c in CAND_COLS.values())},
       j.extra, cj.extra, coalesce(cj.version, 0), cj.updated_at, fj.added_at, coalesce(cj.notes_from_job, true)
  from candidates c
  join feed_jobs fj on fj.feed = c.feed and (c.since is null or fj.added_at >= c.since)
  join jobs j on j.id = fj.job and (j.owner is null or j.owner = c.id)
  left join candidate_jobs cj on cj.candidate = c.id and cj.job = j.id
  left join (select job, string_agg(body, E'\\n\\n' order by id) as body from notes where candidate = %(c)s group by job) n on n.job = j.id
 where c.id = %(c)s {{where}}
 order by fj.position"""
_N_JOB, _N_CAND = len(_JOB_TEXT), len(CAND_COLS)
_AT = 6 + _N_JOB + _N_CAND  # where j.extra is in a view record; then cj.extra, version, updated_at, added_at, notes_from_job

_JD_VIEW = """
select j.id, j.job_id, j.jd_title, j.description, j.jd_extra, cj.jd
  from candidates c
  join feed_jobs fj on fj.feed = c.feed and (c.since is null or fj.added_at >= c.since)
  join jobs j on j.id = fj.job and (j.owner is null or j.owner = c.id)
  left join candidate_jobs cj on cj.candidate = c.id and cj.job = j.id
 where c.id = %s and case when cj.jd is null then j.description is not null or j.jd_title is not null
                          else cj.jd ->> 'hidden' is null end {where}
 order by coalesce(cj.jd_seq, j.jd_seq), fj.position"""


SINCE_TOLERANCE = 0.001  # seconds: float rounding of a database time sent as epoch seconds (no change lands that close by chance)


class _Row:
    __slots__ = ("key", "vals", "version", "exists", "dirty", "notes", "changed", "job_id", "new")

    def __init__(self, key, vals, version, exists, job_id, new=False):
        self.key, self.vals, self.version, self.exists, self.job_id, self.new = key, vals, version, exists, job_id, new
        self.dirty, self.notes, self.changed = {}, [], None


class DbStore:
    kind = "db"
    workbook = None

    def __init__(self, candidate, write=False, source="tracker_tool", conn=None):
        self.candidate, self.write, self.source = candidate, write, source
        self._own_conn = conn is None
        self.conn = conn or track(connect())  # also closed with the workbooks when the command ends (tracker_store.close_all)
        with database_errors("read the tracker"):
            row = self.conn.execute("select tracker_name, master_columns, jd_columns, excluded_columns from candidates where id = %s",
                                    (candidate,)).fetchone()
        if row is None:
            self.close()
            raise Refused(f'No tracker in the database for "{candidate}".')
        with database_errors("read the tracker"):  # row-level security, where the database has it, keys on this
            self.conn.execute("select set_config('app.candidate', %s, false)", (candidate,))
        self.label = row[0]
        self._cols = {MASTER: list(row[1]), JDS: list(row[2]), EXCL: list(row[3])}
        self._added_cols = []
        # Master Tracker rows, loaded on first use (write mode keeps every change here until save): find() loads only the job it is asked
        # for, and anything that needs every row (rows, table, append_rows) loads them all, keeping the rows already loaded
        self._rows, self._by_key, self._all = None, {}, False
        self._plans = {}
        self._appended = {MASTER: [], JDS: []}
        self._deleted = []
        self._next_key = -1
        self._since = {}  # {JOB ID: time}: unchanged_since() was asked; that job's save holds only if it is still unchanged then

    # ----- reading
    def has_sheet(self, name):
        return name in (MASTER, JDS, EXCL)

    def _check(self, name):
        if not self.has_sheet(name):
            raise Refused(f'The workbook has no "{name}" sheet.')

    def columns(self, name=MASTER):
        self._check(name)
        return list(self._cols[name])

    def _query(self, where="", args=None):
        sql = _VIEW.replace("{where}", where)
        with database_errors("read the tracker"):
            return self.conn.execute(sql, dict({"c": self.candidate}, **(args or {}))).fetchall()

    def _plan(self, cols):
        """Where each of cols comes from in a view record: worked out once per column list, not once per cell (a 12,000-job tracker
        has 400,000 cells)."""
        key = tuple(cols)
        plan = self._plans.get(key)
        if plan is None:
            cand_order = list(CAND_COLS.values())
            plan = []
            for h in cols:
                k = norm(h)
                if not k:
                    plan.append(("none", None, None))
                elif k == "job id":
                    plan.append(("id", None, None))
                elif k == NOTES:
                    plan.append(("notes", None, None))
                elif k in CAND_COLS:  # the candidate's value, else the job's
                    c = CAND_COLS[k]
                    plan.append(("cand", 6 + _N_JOB + cand_order.index(c), 6 + _JOB_TEXT.index(c)))
                elif k in FEED_COLS:
                    plan.append(("rec", k, 2 if k == "priority" else 3))
                elif k in JOB_COLS:
                    plan.append(("rec", k, 6 + _JOB_TEXT.index(JOB_COLS[k])))
                else:
                    plan.append(("extra", k, None))
            self._plans[key] = plan
        return plan

    def _values(self, rec, cols):
        """One view record -> the row tuple in the order of cols."""
        cextra = rec[_AT + 1] or {}
        out = []
        for kind, a, b in self._plan(cols):
            if kind == "none":
                v = None
            elif kind == "id":
                v = rec[1]
            elif kind == "notes":
                v = "\n\n".join(x for x in ((rec[4] if rec[_AT + 5] else None), rec[5]) if x) or None
            elif kind == "cand":
                v = rec[a] if rec[a] is not None else rec[b]
            elif a in cextra:  # a value this candidate's copy of a shared job differs in
                v = cextra[a]
            elif kind == "rec":
                v = rec[b]
            else:
                v = (rec[_AT] or {}).get(a)
            out.append(None if v is None or v == "" else v)
        return tuple(out)

    def _row_from(self, rec):
        vals = list(self._values(rec, self._cols[MASTER]))
        if self._added_cols:  # a column added in this session is empty in every row until the command fills it
            hm = header_map(self._cols[MASTER])
            for name in self._added_cols:
                vals[hm[norm(name)]] = None
        return _Row(rec[0], vals, rec[_AT + 2], rec[_AT + 2] > 0, rec[1])

    def _load(self):
        """Every Master Tracker row (the rows already loaded are kept, with their changes)."""
        if not self._all:
            have = self._by_key
            rows = [have.get(rec[0]) or self._row_from(rec) for rec in self._query()]
            rows += [r for r in (self._rows or []) if r.new]
            self._rows, self._by_key, self._all = rows, {r.key: r for r in rows}, True
        return self._rows

    def _row(self, key):
        r = self._by_key.get(key)
        if r is None:
            self._load()
            r = self._by_key[key]
        return r

    def _jd_rows(self, job=None):
        sql = _JD_VIEW.replace("{where}", "and upper(j.job_id) = %s" if job else "")
        with database_errors("read the JD Store"):
            return self.conn.execute(sql, (self.candidate, text(job).upper()) if job else (self.candidate,)).fetchall()

    def _jd_values(self, rec, cols):
        _, job_id, title, desc, extra, own = rec
        vals = dict(extra or {}, **{"job id": job_id, "job title": title, "full job description": desc})
        if own:  # the candidate's own JD values replace the job's
            vals = dict(own, **{"job id": job_id})
        return tuple(_blank(vals.get(norm(h))) for h in cols)

    def _excluded(self):
        with database_errors("read Excluded Jobs"):
            return self.conn.execute('select id, "values" from excluded_jobs where candidate = %s order by id', (self.candidate,)).fetchall()

    def table(self, name, job=None):
        """job: only that job's rows are needed (a hint: the database reads just those; the caller still filters)."""
        self._check(name)
        cols = self._cols[name]
        if name == MASTER:
            if self.write:
                rows = [tuple(r.vals) for r in self._load()]
            elif job:
                rows = [self._values(rec, cols) for rec in self._query("and upper(j.job_id) = %(job)s", {"job": text(job).upper()})]
            else:
                rows = [self._values(rec, cols) for rec in self._query()]
        elif name == JDS:
            rows = [self._jd_values(rec, cols) for rec in self._jd_rows(job)]
        else:
            rows = [tuple(_blank((vals or {}).get(norm(h))) for h in cols) for _, vals in self._excluded()]
        return tuple(cols), iter(rows)

    def rows(self, name=MASTER):
        self._check(name)
        if name == MASTER:
            return [(r.key, tuple(r.vals)) for r in self._load()]
        if name == JDS:
            return [(rec[0], self._jd_values(rec, self._cols[JDS])) for rec in self._jd_rows()]
        return [(i, tuple(_blank((vals or {}).get(norm(h))) for h in self._cols[EXCL])) for i, vals in self._excluded()
                if i not in self._deleted]

    def find(self, job, name=MASTER):
        need(header_map(self._cols[MASTER]), "Job ID", MASTER)
        want = text(job).upper()
        if self._all:
            return next((r.key for r in self._rows if text(r.job_id).upper() == want), None)
        recs = self._query("and upper(j.job_id) = %(job)s", {"job": want})  # the first row of that Job ID, in tracker order
        if not recs:
            return None
        key = recs[0][0]
        if key not in self._by_key:
            r = self._row_from(recs[0])
            self._rows = (self._rows or []) + [r]
            self._by_key[key] = r
        return key

    def _idx(self, col):
        return need(header_map(self._cols[MASTER]), col, MASTER)

    def get(self, key, col, name=MASTER):
        i = self._idx(col)
        return self._row(key).vals[i]

    def version(self, key):
        """The version of the job's row this store read (0: the candidate never acted on it)."""
        return self._row(key).version

    # ----- writing (kept in memory until save)
    def set(self, key, col, value, link=KEEP, name=MASTER):
        i = self._idx(col)
        r = self._row(key)
        if norm(col) == NOTES:
            old = text(r.vals[i])
            new = text(value)
            if new == old:
                return
            if not new.startswith(old):
                raise Refused("Notes are only added to in the database; earlier notes are never replaced.")
            self.append_note(key, new[len(old):].lstrip("\n"))
            return
        if _blank(value) == _blank(r.vals[i]) and norm(col) not in r.dirty:
            return  # the same value: no change, no new version, nothing logged
        if r.changed is None:
            r.changed = {}
        if norm(col) not in r.changed:
            r.changed[norm(col)] = (col, r.vals[i])
        r.vals[i] = _blank(value)
        r.dirty[norm(col)] = r.vals[i]

    def append_note(self, key, line):
        i = self._idx("Notes")
        r = self._row(key)
        old = text(r.vals[i])
        r.vals[i] = (old + "\n\n" if old else "") + line
        r.notes.append(line)

    def ensure_column(self, col_name, width):
        cols = self._cols[MASTER]
        hm = header_map(cols)
        if norm(col_name) in hm:
            return hm[norm(col_name)] + 1, False
        pos = next((i for i, h in enumerate(cols) if h in (None, "")), len(cols))
        if pos == len(cols):
            cols.append(col_name)
            for r in self._rows or []:  # rows loaded later get the column from _row_from
                r.vals.append(None)
        else:
            cols[pos] = col_name
        self._added_cols.append(col_name)
        return pos + 1, True

    def append_rows(self, name, rows):
        self._check(name)
        if name == MASTER:
            cols = self._cols[MASTER]
            self._load()
            for vals in rows:
                key, self._next_key = self._next_key, self._next_key - 1
                hm = {norm(h): v for h, v in vals.items()}
                r = _Row(key, [_blank(hm.get(norm(h))) for h in cols], 0, False, text(hm.get("job id")), new=True)
                r.dirty = {k: as_text(v) for k, v in hm.items()}
                self._rows.append(r)
                self._by_key[key] = r
        else:
            self._appended[name].extend(rows)
        return len(rows)

    def delete_rows(self, name, keys):
        if name != EXCL:
            raise Refused(f"Rows of the {name} sheet are not deleted in the database.")
        self._deleted.extend(keys)

    def save(self):
        changed = [r for r in (self._rows or []) if r.dirty or r.notes]
        with database_errors("save the change"):
            with self.conn.transaction():
                if self._added_cols:  # locked, so two writers adding columns at the same time keep both
                    cols = list(self.conn.execute("select master_columns from candidates where id = %s for update",
                                                  (self.candidate,)).fetchone()[0])
                    for name in self._added_cols:
                        if norm(name) not in header_map(cols):
                            cols.append(name)
                            _event(self.conn, self.candidate, None, "column added", None, name, self.source)
                    self.conn.execute("update candidates set master_columns = %s where id = %s", (cols, self.candidate))
                    self._cols[MASTER] = cols
                feed = self.conn.execute("select feed from candidates where id = %s", (self.candidate,)).fetchone()[0]
                for r in changed:
                    if r.new:
                        jid = _insert_job(self.conn, self.candidate, feed, r.dirty, source=self.source)
                        _event(self.conn, self.candidate, jid, "row added", None, r.job_id, self.source)
                    else:
                        self._save_row(r)
                for rec in self._appended[JDS]:
                    _store_jd(self.conn, self.candidate, rec)
                if self._deleted:
                    for i, vals in self.conn.execute('delete from excluded_jobs where candidate = %s and id = any(%s) returning id, "values"',
                                                     (self.candidate, list(self._deleted))).fetchall():
                        _event(self.conn, self.candidate, None, "Excluded Jobs row deleted", json.dumps(vals, sort_keys=True), None, self.source)
        # saved: read it again on next use (new rows have their ids, versions went up, other writers' columns are in)
        self._rows, self._by_key, self._all = None, {}, False
        self._appended[JDS], self._deleted, self._added_cols = [], [], []

    def _save_row(self, r):
        cand = {CAND_COLS[k]: ("" if v is None else v) for k, v in r.dirty.items() if k in CAND_COLS}
        extra = {k: ("" if v is None else v) for k, v in r.dirty.items() if k not in CAND_COLS and k != NOTES}
        if r.exists:
            sets = "".join(f", {c} = %({c})s" for c in cand)
            since = self._since.get(text(r.job_id).upper())
            # with unchanged_since() asked: the job must still be unchanged since that time when it is written (one statement, so a
            # change landing between the check and this save makes the save refuse instead of being written over)
            held = " and updated_at <= to_timestamp(%(since)s)" if since is not None else ""
            cur = self.conn.execute(
                f"""update candidate_jobs set version = version + 1, updated_at = now(), extra = extra || %(extra)s::jsonb {sets}
                     where candidate = %(cand)s and job = %(job)s and version = %(version)s{held}""",
                dict(cand, extra=json.dumps(extra), cand=self.candidate, job=r.key, version=r.version,
                     since=None if since is None else since + SINCE_TOLERANCE))
        else:
            cols = ", ".join(["candidate", "job", "extra"] + list(cand))
            vals = ", ".join(["%(cand)s", "%(job)s", "%(extra)s::jsonb"] + [f"%({c})s" for c in cand])
            cur = self.conn.execute(f"insert into candidate_jobs ({cols}) values ({vals}) on conflict do nothing",
                                    dict(cand, extra=json.dumps(extra), cand=self.candidate, job=r.key))
        if cur.rowcount != 1:
            now = self._query("and j.id = %(job)s", {"job": r.key})
            current = dict(zip(self._cols[MASTER], self._values(now[0], self._cols[MASTER]))) if now else {}
            raise Conflict(f"{r.job_id} was changed by someone else after it was read. Reload and try again. Nothing was changed.", current)
        for k, (col, old) in (r.changed or {}).items():
            if k in r.dirty and _blank(old) != _blank(r.dirty[k]):
                _event(self.conn, self.candidate, r.key, col, old, r.dirty[k], self.source)
        for line in r.notes:
            self.conn.execute("insert into notes (candidate, job, body, source) values (%s, %s, %s, %s)", (self.candidate, r.key, line, self.source))
            _event(self.conn, self.candidate, r.key, "Notes", None, line, self.source)

    # ----- the saved state, for the read-back checks
    def saved_row(self, key, name=MASTER):
        return self.saved_rows([key])[key]

    def saved_rows(self, keys):
        recs = self._query("and j.id = any(%(jobs)s)", {"jobs": list(keys)})
        return {rec[0]: self._values(rec, self._cols[MASTER]) for rec in recs}

    def saved_table(self, name=MASTER):
        fresh = DbStore(self.candidate, conn=self.conn)
        return fresh.table(name)

    def unchanged_since(self, epoch, job=None):
        """False when that job changed after epoch (seconds): the database's form of Excel's "saved by someone else" check. Exact (the
        times come from this database; only float rounding is allowed for), and it holds until this store's save: a change to the job
        after epoch, even one landing after this check, makes the save refuse (Conflict)."""
        if job:
            self._since[text(job).upper()] = float(epoch)
        with database_errors("read the tracker"):
            rec = self.conn.execute(
                """select coalesce(cj.updated_at, fj.added_at) from candidates c join feed_jobs fj on fj.feed = c.feed
                     join jobs j on j.id = fj.job and (j.owner is null or j.owner = c.id)
                     left join candidate_jobs cj on cj.candidate = c.id and cj.job = j.id
                    where c.id = %s and upper(j.job_id) = upper(%s) order by fj.position limit 1""", (self.candidate, job or "")).fetchone()
        return rec is None or rec[0].timestamp() <= epoch + SINCE_TOLERANCE

    def changed_since_open(self):
        return False  # concurrent changes are caught per job at save (Conflict)

    def load_state(self, name):
        with database_errors("read the tracker"):
            rec = self.conn.execute("select value from candidate_state where candidate = %s and name = %s", (self.candidate, name)).fetchone()
        return rec[0] if rec else None

    def save_state(self, name, value):
        with database_errors("save the change"):
            with self.conn.transaction():
                self.conn.execute("""insert into candidate_state (candidate, name, value) values (%s, %s, %s::jsonb)
                                     on conflict (candidate, name) do update set value = excluded.value""",
                                  (self.candidate, name, json.dumps(value)))

    # Excel-only upkeep: nothing to do in the database
    def upkeep_dashboard(self, end):
        return []

    def upkeep_lists_and_ranges(self, end):
        return []

    def upkeep_check(self, end):
        return []

    def close(self):
        """Closes this store's own connection (one a caller gave stays open)."""
        if self._own_conn:
            try:
                self.conn.close()
            except Exception:
                pass
            if self.conn in _OPEN:
                _OPEN.remove(self.conn)


def _visible_to_others(conn, candidate, jid):
    """Whether another candidate's tracker has this job (their feed received it)."""
    return conn.execute("select exists (select 1 from feed_jobs fj join candidates c on c.feed = fj.feed where fj.job = %s and c.id <> %s)",
                        (jid, candidate)).fetchone()[0]


def _insert_job(conn, candidate, feed, vals, cand_vals=None, notes=None, source="import", workbook=False):
    """A job in the candidate's feed. vals: {norm(header): text} of its columns (import-feed: every column, the status and Notes
    included); cand_vals and notes: what the candidate did with it (a workbook import), kept in their own row.

    A new job (the candidate's own below JOB-1001, or a feed job nobody has yet) is created with these values. A job that already exists
    is never changed: the values in which this candidate's copy differs are kept in their own row, so they read back as they gave them
    and nobody else's view changes. Returns the job's id."""
    job_id = text(vals.get("job id"))
    n = job_no(job_id)
    owner = candidate if n is None or n < FEED_FIRST_ID else None
    cols = list(dict.fromkeys(list(JOB_COLS.values()) + list(CAND_COLS.values())))
    # "owner is null" and "owner = %s" (not "is not distinct from") so the (owner, job_id) index serves the lookup
    rec = (conn.execute(f"select id, {', '.join(cols)}, notes, extra from jobs where owner is null and job_id = %s", (job_id,))
           if owner is None else
           conn.execute(f"select id, {', '.join(cols)}, notes, extra from jobs where owner = %s and job_id = %s", (owner, job_id))).fetchone()
    created = rec is None
    if created:
        job = {c: vals.get(k) for k, c in JOB_COLS.items() if k != "job id"}
        job.update({c: vals.get(k) for k, c in CAND_COLS.items()})
        extra = {k: v for k, v in vals.items() if k not in JOB_COLS and k not in FEED_COLS and k not in CAND_COLS and k != NOTES
                 and v is not None}
        names = ["owner", "job_id", "notes", "extra"] + list(job)
        jid = conn.execute(f"insert into jobs ({', '.join(names)}) values ({', '.join(['%s'] * len(names))}) returning id",
                           [owner, job_id, vals.get(NOTES), json.dumps(extra)] + list(job.values())).fetchone()[0]
        shared, shared_extra, shared_notes = {}, {}, None
    else:
        jid = rec[0]
        shared = dict(zip(cols, rec[1:1 + len(cols)]))
        shared_notes, shared_extra = rec[1 + len(cols)], rec[2 + len(cols)] or {}
    conn.execute("insert into feed_jobs (feed, job, priority, tier_reason) values (%s, %s, %s, %s) on conflict do nothing",
                 (feed, jid, vals.get("priority"), vals.get("tier reason")))
    fj = conn.execute("select priority, tier_reason from feed_jobs where feed = %s and job = %s", (feed, jid)).fetchone()
    own_cand = {CAND_COLS[k]: v for k, v in (cand_vals or {}).items() if k in CAND_COLS and v is not None}
    own_extra = {}
    if not created:  # keep this copy's differing values in the candidate's own row
        for k, v in vals.items():
            if k in ("job id", NOTES):
                continue
            cur = (fj[0] if k == "priority" else fj[1]) if k in FEED_COLS else shared.get(JOB_COLS[k]) if k in JOB_COLS else \
                shared.get(CAND_COLS[k]) if k in CAND_COLS else shared_extra.get(k)
            if _blank(v) != _blank(cur):
                if k in CAND_COLS:
                    own_cand[CAND_COLS[k]] = v if v is not None else ""
                else:
                    own_extra[k] = v if v is not None else ""
        for k, c in CAND_COLS.items():  # an empty cell of the candidate's where the feed gave a value
            if k in (cand_vals or {}) and cand_vals[k] is None and shared.get(c) is not None:
                own_cand[c] = ""
    hide_feed_notes = workbook and bool(shared_notes)
    if own_cand or own_extra or notes or hide_feed_notes:
        names = ["candidate", "job", "extra", "notes_from_job"] + list(own_cand)
        conn.execute(f"""insert into candidate_jobs ({', '.join(names)}) values ({', '.join(['%s'] * len(names))})
                         on conflict (candidate, job) do update set extra = candidate_jobs.extra || excluded.extra""",
                     [candidate, jid, json.dumps(own_extra), not workbook] + list(own_cand.values()))
        if notes:
            conn.execute("insert into notes (candidate, job, body, source) values (%s, %s, %s, %s)", (candidate, jid, notes, source))
    return jid


def _store_jd(conn, candidate, rec, workbook=False, known=None):
    """A JD Store row of the candidate's tracker (by Job ID). The job's description is set when it has none and no other candidate has the
    job; otherwise a differing description is kept in the candidate's own row. Either way the row takes the candidate's JD order.
    known: {JOB ID in capitals: job id} of the tracker's jobs when the caller has them (an import), so no lookup is needed.
    Returns the job's id, or None when the tracker has no such job."""
    vals = {norm(h): as_text(v) for h, v in rec.items() if norm(h)}
    if known is not None:
        jid = known.get(text(vals.get("job id")).upper())
        found = conn.execute("select id, jd_title, description, jd_extra from jobs where id = %s", (jid,)).fetchone() if jid else None
    else:
        found = conn.execute(
            """select j.id, j.jd_title, j.description, j.jd_extra from candidates c join feed_jobs fj on fj.feed = c.feed
                 join jobs j on j.id = fj.job and (j.owner is null or j.owner = c.id)
                where c.id = %s and upper(j.job_id) = upper(%s) order by fj.position limit 1""", (candidate, text(vals.get("job id")))).fetchone()
    if found is None:
        return None
    jid, title, desc, jextra = found
    mine = {k: v for k, v in vals.items() if k != "job id" and v is not None}
    shared = dict({k: v for k, v in (jextra or {}).items()}, **{k: v for k, v in (("job title", title), ("full job description", desc)) if v is not None})
    if title is None and desc is None and not jextra and not _visible_to_others(conn, candidate, jid):
        extra = {k: v for k, v in mine.items() if k not in JD_KNOWN}
        conn.execute("update jobs set jd_title = %s, description = %s, jd_extra = %s::jsonb, jd_seq = nextval('jd_seq') where id = %s",
                     (vals.get("job title"), vals.get("full job description"), json.dumps(extra), jid))
        return jid
    own = None if mine == shared else mine
    conn.execute("""insert into candidate_jobs (candidate, job, jd, jd_seq, notes_from_job) values (%s, %s, %s::jsonb, nextval('jd_seq'), %s)
                    on conflict (candidate, job) do update set jd = excluded.jd, jd_seq = excluded.jd_seq""",
                 (candidate, jid, json.dumps(own) if own is not None else None, not workbook))
    return jid


def import_workbook(conn, path, candidate, name=None, feed=None, source="import"):
    """Copies a workbook tracker into the database as candidate's tracker: its columns, every Master Tracker row with a Job ID (the job's
    feed values to the job, the candidate's own values and Notes to their row), the JD Store and Excluded Jobs. Returns counts."""
    import openpyxl
    create_schema(conn)
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        def sheet_rows(sheet):
            if sheet not in wb.sheetnames:
                return [], []
            it = wb[sheet].iter_rows(values_only=True)
            head = list(next(it, ()))
            while head and head[-1] in (None, ""):
                head.pop()
            return head, [r for r in it]
        mh, mrows = sheet_rows(MASTER)
        jh, jrows = sheet_rows(JDS)
        eh, erows = sheet_rows(EXCL)
        feed = feed or candidate
        with database_errors("import the tracker"), conn.transaction():
            conn.execute("select set_config('app.candidate', %s, false)", (candidate,))  # row-level security, where the database has it
            if conn.execute("select 1 from candidates where id = %s", (candidate,)).fetchone():
                raise Refused(f'The database already has a tracker for "{candidate}".')
            conn.execute("insert into feeds (id) values (%s) on conflict do nothing", (feed,))
            conn.execute("""insert into candidates (id, name, feed, tracker_name, master_columns, jd_columns, excluded_columns)
                            values (%s, %s, %s, %s, %s, %s, %s)""",
                         (candidate, name or candidate, feed, os.path.basename(path), [as_text(h) for h in mh],
                          [as_text(h) for h in jh], [as_text(h) for h in eh]))
            mhm = header_map(mh)
            n, jobs, known = 0, [], {}
            for r in mrows:
                vals = {k: as_text(r[i]) if i < len(r) else None for k, i in mhm.items()}
                if not text(vals.get("job id")):
                    continue
                # the job's own columns to the job; what the candidate did (status, dates, corrections, Notes) to their row
                shared = {k: v for k, v in vals.items() if k not in CAND_COLS and k != NOTES}
                cand = {k: v for k, v in vals.items() if k in CAND_COLS}
                jobs.append(_insert_job(conn, candidate, feed, shared, cand_vals=cand, notes=vals.get(NOTES), source=source, workbook=True))
                known.setdefault(text(vals.get("job id")).upper(), jobs[-1])  # the first row of a Job ID, as the tracker's lookups find it
                n += 1
            stored = [_store_jd(conn, candidate, dict(zip(jh, r)), workbook=True, known=known) for r in jrows if any(v is not None for v in r)]
            jd = sum(1 for x in stored if x is not None)
            # a shared description this candidate's JD Store does not have stays out of their view
            conn.execute(f"""insert into candidate_jobs (candidate, job, jd, notes_from_job)
                             select %s, j.id, '{{"{HIDDEN}": "1"}}'::jsonb, false from jobs j
                              where j.id = any(%s) and not (j.id = any(%s)) and (j.description is not null or j.jd_title is not null)
                             on conflict (candidate, job) do update set jd = excluded.jd""", (candidate, jobs, [x for x in stored if x]))
            ex = 0
            for r in erows:
                if any(v is not None for v in r):
                    conn.execute('insert into excluded_jobs (candidate, "values") values (%s, %s::jsonb)',
                                 (candidate, json.dumps({norm(h): as_text(r[i]) for i, h in enumerate(eh) if norm(h) and i < len(r) and r[i] is not None})))
                    ex += 1
            # fresh statistics, so the first commands on this tracker are planned for its real size
            conn.execute("analyze jobs, feed_jobs, candidate_jobs, notes, excluded_jobs")
        return {"jobs": n, "descriptions": jd, "excluded": ex}
    finally:
        wb.close()


DATA_SHEETS = (MASTER, JDS, EXCL)
TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Master Job Tracker - TEMPLATE.xlsx")


def export_tables(conn, candidate):
    """The candidate's tracker as plain data: {"name": tracker name, "sheets": {sheet: {"columns": [...], "rows": [[...], ...]}}}
    for the Master Tracker, JD Store and Excluded Jobs, values as the database keeps them (text, None for empty). JSON-safe."""
    st = DbStore(candidate, conn=conn)
    try:
        sheets = {}
        for name in DATA_SHEETS:
            head, it = st.table(name)
            sheets[name] = {"columns": list(head), "rows": [list(r) for r in it]}
        return {"name": st.label, "sheets": sheets}
    finally:
        st.close()


def _link(header, value):
    return norm(header) in ("job url", "resume path") and isinstance(value, str) and value.lower().startswith(("http://", "https://"))


def write_workbook(tables, path):
    """A new workbook at path from export_tables' data: the template's sheets (its EXAMPLE rows removed, as tracker_tool init does),
    each data sheet's header row replaced by the tables' columns and its rows written as given. Text stays text (a value starting with
    "=" is never a formula); a Job URL or Resume Path link is clickable. Needs no database. Returns counts."""
    import openpyxl
    if os.path.exists(path):
        raise Refused(f"{path} already exists; export writes a new file only. Nothing was changed.")
    if not os.path.isfile(TEMPLATE):
        raise Refused(f"The template is missing: {TEMPLATE}.")
    wb = openpyxl.load_workbook(TEMPLATE)
    counts = {}
    for name in DATA_SHEETS:
        data = (tables.get("sheets") or {}).get(name)
        if name not in wb.sheetnames or data is None:
            continue
        ws = wb[name]
        for r in reversed([r for r in range(2, ws.max_row + 1) if text(ws.cell(r, 1).value).upper() == "EXAMPLE"]):
            ws.delete_rows(r)
        cols = list(data["columns"])
        for c in range(1, max(ws.max_column, len(cols)) + 1):
            ws.cell(1, c).value = cols[c - 1] if c <= len(cols) else None
        for r, vals in enumerate(data["rows"], 2):
            for c, v in enumerate(vals, 1):
                if v is None or v == "":
                    continue
                cell = ws.cell(r, c)
                cell.value = v
                if isinstance(v, str):
                    cell.data_type = "s"
                    if c <= len(cols) and _link(cols[c - 1], v):
                        cell.hyperlink = v
        counts[name] = len(data["rows"])
    wb.save(path)
    return counts


def export_workbook(conn, candidate, path):
    """export_tables then write_workbook (the server sends the tables; the owner's computer writes the workbook)."""
    if os.path.exists(path):
        raise Refused(f"{path} already exists; export writes a new file only. Nothing was changed.")
    return write_workbook(export_tables(conn, candidate), path)


def _non_empty(rows):
    """[(row number in the sheet, row values)] of the rows that hold any value."""
    return [(i, r) for i, r in enumerate(rows, 2) if any(v not in (None, "") for v in r)]


def compare_workbook(conn, candidate, path, limit=None):
    """Every difference between a workbook tracker and the candidate's database tracker, as text lines (none: the same). Columns are
    compared by position, rows in order (empty rows skipped), cells as the database keeps them (as_text)."""
    import openpyxl
    tables = export_tables(conn, candidate)["sheets"]
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    diffs = []
    try:
        for name in DATA_SHEETS:
            mine = tables[name]
            if name not in wb.sheetnames:
                diffs.append(f"{name}: the workbook has no such sheet")
                continue
            it = wb[name].iter_rows(values_only=True)
            head = [as_text(h) for h in next(it, ())]
            while head and head[-1] in (None, ""):
                head.pop()
            cols = [as_text(h) for h in mine["columns"]]
            while cols and cols[-1] in (None, ""):
                cols.pop()
            if head != cols:
                diffs.append(f"{name}: columns differ: workbook {head} / database {cols}")
                continue
            book = _non_empty([[as_text(v) for v in r[:len(head)]] + [None] * (len(head) - len(r)) for r in it])
            base = _non_empty([[as_text(v) for v in r] for r in mine["rows"]])
            for k in range(max(len(book), len(base))):
                if k >= len(base):
                    diffs.append(f"{name} row {book[k][0]}: only in the workbook: {[v for v in book[k][1] if v not in (None, '')][:4]}")
                    continue
                if k >= len(book):
                    diffs.append(f"{name}: database row {k + 1} is not in the workbook: {[v for v in base[k][1] if v not in (None, '')][:4]}")
                    continue
                (rn, a), (_, b) = book[k], base[k]
                for c, h in enumerate(head):
                    x, y = _blank(a[c] if c < len(a) else None), _blank(b[c] if c < len(b) else None)
                    if x != y:
                        diffs.append(f"{name} row {rn}: {h}: workbook {x!r} / database {y!r}")
                if limit and len(diffs) >= limit:
                    return diffs
    finally:
        wb.close()
    return diffs


def main(argv):
    import argparse
    p = argparse.ArgumentParser(prog="tracker_store_db.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("import")
    s.add_argument("workbook")
    s.add_argument("--candidate", required=True)
    s.add_argument("--name")
    s.add_argument("--feed")
    for cmd in ("export", "compare"):
        s = sub.add_parser(cmd)
        s.add_argument("--candidate", required=True)
        s.add_argument("workbook")
    a = p.parse_args(argv)
    try:
        conn = connect()
        if a.cmd == "export":
            n = export_workbook(conn, a.candidate, a.workbook)
            print(f"Exported db:{a.candidate} to {a.workbook}: " + ", ".join(f"{v} {k} row(s)" for k, v in n.items()) + ".")
            return 0
        if a.cmd == "compare":
            diffs = compare_workbook(conn, a.candidate, a.workbook)
            if not diffs:
                print(f"The same: {a.workbook} and db:{a.candidate} hold the same data.")
                return 0
            print(f"{len(diffs)} difference(s) between {a.workbook} and db:{a.candidate}" + (" (the first 50)" if len(diffs) > 50 else "") + ":")
            for line in diffs[:50]:
                print("  " + line)
            return 1
        n = import_workbook(conn, a.workbook, a.candidate, name=a.name, feed=a.feed)
        print(f"Imported {n['jobs']} job(s), {n['descriptions']} description(s) and {n['excluded']} excluded row(s) as db:{a.candidate}.")
        return 0
    except Refused as e:
        print("REFUSED: " + str(e))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
