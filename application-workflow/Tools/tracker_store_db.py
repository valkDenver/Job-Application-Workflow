"""The database implementation of the tracker storage layer (tracker_store.py, migration Phase 1): a candidate's Master Job Tracker kept
in Postgres on the Data model tables, read and written through the same interface as the Excel workbook, so tracker_tool.py and Dice's
tracker_io.py run unchanged on it. Chosen by the target "db:<candidate>"; the database is the one TRACKER_DATABASE_URL names
(a postgresql:// URL; the server sets it, a candidate's own computer never does).

Data model (the migration plan's): each job is stored once (jobs); Priority and Tier Reason are per feed (feed_jobs); what a candidate
does with a job is in their own row (candidate_jobs), created the first time they act on it, with Notes lines (notes) and a change log
(events). A candidate's tracker is every job their feed received since their start, in the order the feed received them, joined to their
own rows: a column the candidate changed shows their value, any other the job's value as the feed gave it.

  python tracker_store_db.py import "<tracker.xlsx>" --candidate <id> [--feed <id>]
                                  copies a workbook tracker into the database (the database must be empty for that candidate)

What differs from Excel, on purpose:
  - No lock file and no file time: every change carries the version of the job it was based on, and a save based on an older version
    is refused ("changed by someone else") with nothing written. unchanged_since() asks when that job last changed.
  - Notes are only ever added to: each added line is its own note; a Notes cell imported from a workbook is one note, word for word.
  - Values are text. A workbook's date cell is imported as YYYY-MM-DD (YYYY-MM-DD HH:MM when it has a time); numbers as written.
  - No dropdowns, formulas, Dashboard, Read Me, column widths or cell styles: the upkeep_* methods change nothing.
"""
import datetime as _dt, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tracker_store import MASTER, JDS, EXCL, KEEP, Conflict, Refused, norm, text, header_map, need, job_no, track  # noqa: E402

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
JD_COLS = {"job id": None, "job title": "jd_title", "full job description": "description"}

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
    extra jsonb not null default '{{}}',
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
create table if not exists events (
    id bigserial primary key,
    candidate text not null references candidates(id),
    job bigint not null references jobs(id),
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


def connect(url=None):
    url = url or os.environ.get("TRACKER_DATABASE_URL")
    if not url:
        raise Refused("TRACKER_DATABASE_URL is not set, so there is no tracker database to use.")
    try:
        import psycopg
    except ImportError:
        raise Refused('The database needs the psycopg package: pip install "psycopg[binary]"')
    try:
        return psycopg.connect(url, autocommit=True)  # each save is one explicit transaction
    except psycopg.Error as e:
        raise Refused(f"Could not reach the tracker database ({type(e).__name__}). Nothing was changed.")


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


_VIEW = f"""
select j.id, j.job_id, fj.priority, fj.tier_reason, j.notes, n.body,
       {", ".join(f"j.{c}" for c in _JOB_TEXT)},
       {", ".join(f"cj.{c}" for c in CAND_COLS.values())},
       j.extra, cj.extra, coalesce(cj.version, 0), cj.updated_at, fj.added_at
  from candidates c
  join feed_jobs fj on fj.feed = c.feed and (c.since is null or fj.added_at >= c.since)
  join jobs j on j.id = fj.job and (j.owner is null or j.owner = c.id)
  left join candidate_jobs cj on cj.candidate = c.id and cj.job = j.id
  left join (select job, string_agg(body, E'\\n\\n' order by id) as body from notes where candidate = %(c)s group by job) n on n.job = j.id
 where c.id = %(c)s {{where}}
 order by fj.position"""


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
        self.conn = conn or track(connect())  # closed with the workbooks when the command ends (tracker_store.close_all)
        row = self.conn.execute("select tracker_name, master_columns, jd_columns, excluded_columns from candidates where id = %s",
                                (candidate,)).fetchone()
        if row is None:
            raise Refused(f'No tracker in the database for "{candidate}".')
        self.label = row[0]
        self._cols = {MASTER: list(row[1]), JDS: list(row[2]), EXCL: list(row[3])}
        self._cols_changed = False
        self._rows = None  # Master Tracker rows, loaded on first use (write mode keeps every change here until save)
        self._appended = {MASTER: [], JDS: []}
        self._deleted = []
        self._jd = None
        self._next_key = -1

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
        return self.conn.execute(sql, dict({"c": self.candidate}, **(args or {}))).fetchall()

    def _values(self, rec, cols):
        """One view record -> the row tuple in the order of cols."""
        jid, job_id, priority, tier, job_notes, cand_notes = rec[:6]
        n_job = len(_JOB_TEXT)
        job = dict(zip(_JOB_TEXT, rec[6:6 + n_job]))
        cand = dict(zip(CAND_COLS.values(), rec[6 + n_job:6 + n_job + len(CAND_COLS)]))
        jextra, cextra = rec[6 + n_job + len(CAND_COLS)] or {}, rec[7 + n_job + len(CAND_COLS)] or {}
        out = []
        for h in cols:
            k = norm(h)
            if not k:
                v = None
            elif k in cextra:
                v = cextra[k]
            elif k == "job id":
                v = job_id
            elif k in FEED_COLS:
                v = priority if k == "priority" else tier
            elif k == NOTES:
                v = "\n\n".join(x for x in (job_notes, cand_notes) if x) or None
            elif k in CAND_COLS:
                c = CAND_COLS[k]
                v = cand[c] if cand[c] is not None else job[c]
            elif k in JOB_COLS:
                v = job[JOB_COLS[k]]
            else:
                v = jextra.get(k)
            out.append(_blank(v))
        return tuple(out)

    def _load(self):
        if self._rows is None:
            n = 6 + len(_JOB_TEXT) + len(CAND_COLS)
            self._rows = []
            for rec in self._query():
                self._rows.append(_Row(rec[0], list(self._values(rec, self._cols[MASTER])), rec[n + 2], rec[n + 2] > 0, rec[1]))
            self._by_key = {r.key: r for r in self._rows}
        return self._rows

    def _jd_rows(self):
        return self.conn.execute(
            """select j.id, j.job_id, j.jd_title, j.description, j.jd_extra from candidates c
                 join feed_jobs fj on fj.feed = c.feed and (c.since is null or fj.added_at >= c.since)
                 join jobs j on j.id = fj.job and (j.owner is null or j.owner = c.id)
                where c.id = %s and (j.description is not null or j.jd_title is not null) order by j.jd_seq""",
            (self.candidate,)).fetchall()

    def _jd_values(self, rec, cols):
        _, job_id, title, desc, extra = rec
        vals = {"job id": job_id, "job title": title, "full job description": desc}
        return tuple(_blank(vals[norm(h)] if norm(h) in vals else (extra or {}).get(norm(h))) for h in cols)

    def _excluded(self):
        return self.conn.execute('select id, "values" from excluded_jobs where candidate = %s order by id', (self.candidate,)).fetchall()

    def table(self, name):
        self._check(name)
        cols = self._cols[name]
        if name == MASTER:
            rows = [tuple(r.vals) for r in self._load()] if self.write else [self._values(rec, cols) for rec in self._query()]
        elif name == JDS:
            rows = [self._jd_values(rec, cols) for rec in self._jd_rows()]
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
        return next((r.key for r in self._load() if text(r.job_id).upper() == want), None)

    def _idx(self, col):
        return need(header_map(self._cols[MASTER]), col, MASTER)

    def get(self, key, col, name=MASTER):
        i = self._idx(col)
        self._load()
        return self._by_key[key].vals[i]

    def version(self, key):
        """The version of the job's row this store read (0: the candidate never acted on it)."""
        self._load()
        return self._by_key[key].version

    # ----- writing (kept in memory until save)
    def set(self, key, col, value, link=KEEP, name=MASTER):
        i = self._idx(col)
        self._load()
        r = self._by_key[key]
        if norm(col) == NOTES:
            old = text(r.vals[i])
            new = text(value)
            if new == old:
                return
            if not new.startswith(old):
                raise Refused("Notes are only added to in the database; earlier notes are never replaced.")
            self.append_note(key, new[len(old):].lstrip("\n"))
            return
        if r.changed is None:
            r.changed = {}
        if norm(col) not in r.changed:
            r.changed[norm(col)] = (col, r.vals[i])
        r.vals[i] = _blank(value)
        r.dirty[norm(col)] = r.vals[i]

    def append_note(self, key, line):
        i = self._idx("Notes")
        self._load()
        r = self._by_key[key]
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
            for r in self._load():
                r.vals.append(None)
        else:
            cols[pos] = col_name
        self._cols_changed = True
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
        with self.conn.transaction():
            if self._cols_changed:
                self.conn.execute("update candidates set master_columns = %s where id = %s", (self._cols[MASTER], self.candidate))
            feed = self.conn.execute("select feed from candidates where id = %s", (self.candidate,)).fetchone()[0]
            for r in changed:
                if r.new:
                    r.key = _insert_job(self.conn, self.candidate, feed, r.dirty)
                    self._by_key[r.key] = r
                    continue
                self._save_row(r)
            for rec in self._appended[JDS]:
                _store_jd(self.conn, self.candidate, rec)
            if self._deleted:
                self.conn.execute("delete from excluded_jobs where candidate = %s and id = any(%s)", (self.candidate, list(self._deleted)))
        for r in changed:
            if not r.new:
                r.version, r.exists = r.version + 1, True
            r.dirty, r.notes, r.changed, r.new = {}, [], None, False
        self._appended[JDS], self._deleted = [], []
        self._cols_changed = False

    def _save_row(self, r):
        cand = {CAND_COLS[k]: ("" if v is None else v) for k, v in r.dirty.items() if k in CAND_COLS}
        extra = {k: ("" if v is None else v) for k, v in r.dirty.items() if k not in CAND_COLS and k != NOTES}
        if r.exists:
            sets = "".join(f", {c} = %({c})s" for c in cand)
            cur = self.conn.execute(
                f"""update candidate_jobs set version = version + 1, updated_at = now(), extra = extra || %(extra)s::jsonb {sets}
                     where candidate = %(cand)s and job = %(job)s and version = %(version)s""",
                dict(cand, extra=json.dumps(extra), cand=self.candidate, job=r.key, version=r.version))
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
            if k in r.dirty:
                self.conn.execute("insert into events (candidate, job, field, old_value, new_value, source) values (%s, %s, %s, %s, %s, %s)",
                                  (self.candidate, r.key, col, as_text(old), as_text(r.dirty[k]), self.source))
        for line in r.notes:
            self.conn.execute("insert into notes (candidate, job, body, source) values (%s, %s, %s, %s)", (self.candidate, r.key, line, self.source))
            self.conn.execute("insert into events (candidate, job, field, old_value, new_value, source) values (%s, %s, 'Notes', null, %s, %s)",
                              (self.candidate, r.key, line, self.source))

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
        """False when that job changed after epoch (seconds): the database's form of Excel's "saved by someone else" check."""
        rec = self.conn.execute(
            """select coalesce(cj.updated_at, fj.added_at) from candidates c join feed_jobs fj on fj.feed = c.feed
                 join jobs j on j.id = fj.job and (j.owner is null or j.owner = c.id)
                 left join candidate_jobs cj on cj.candidate = c.id and cj.job = j.id
                where c.id = %s and upper(j.job_id) = upper(%s) order by fj.position limit 1""", (self.candidate, job or "")).fetchone()
        return rec is None or rec[0].timestamp() <= epoch + 1.0

    def changed_since_open(self):
        return False  # concurrent changes are caught per job at save (Conflict)

    def load_state(self, name):
        rec = self.conn.execute("select value from candidate_state where candidate = %s and name = %s", (self.candidate, name)).fetchone()
        return rec[0] if rec else None

    def save_state(self, name, value):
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
        pass


def _insert_job(conn, candidate, feed, vals, cand_vals=None, notes=None, source="import"):
    """A job in the candidate's feed: the shared job (or the candidate's own, below JOB-1001) is created unless it exists, and added to the
    feed. vals: {norm(header): text} as the feed gave them (import-feed: every column, the status and Notes included). cand_vals and
    notes: what the candidate did with it (a workbook import), kept in their own row. Returns the job's id."""
    job_id = text(vals.get("job id"))
    n = job_no(job_id)
    owner = candidate if n is None or n < FEED_FIRST_ID else None
    job = {c: vals.get(k) for k, c in JOB_COLS.items() if k != "job id"}
    job.update({c: vals.get(k) for k, c in CAND_COLS.items()})
    extra = {k: v for k, v in vals.items() if k not in JOB_COLS and k not in FEED_COLS and k not in CAND_COLS and k != NOTES and v is not None}
    rec = conn.execute("select id from jobs where owner is not distinct from %s and job_id = %s", (owner, job_id)).fetchone()
    if rec:
        jid = rec[0]
    else:
        cols = ["owner", "job_id", "notes", "extra"] + list(job)
        jid = conn.execute(f"insert into jobs ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) returning id",
                           [owner, job_id, vals.get(NOTES), json.dumps(extra)] + list(job.values())).fetchone()[0]
    conn.execute("insert into feed_jobs (feed, job, priority, tier_reason) values (%s, %s, %s, %s) on conflict do nothing",
                 (feed, jid, vals.get("priority"), vals.get("tier reason")))
    cand = {CAND_COLS[k]: v for k, v in (cand_vals or {}).items() if k in CAND_COLS and v is not None}
    if cand or notes:
        cols = ["candidate", "job"] + list(cand)
        conn.execute(f"insert into candidate_jobs ({', '.join(cols)}) values ({', '.join(['%s'] * len(cols))}) on conflict do nothing",
                     [candidate, jid] + list(cand.values()))
        if notes:
            conn.execute("insert into notes (candidate, job, body, source) values (%s, %s, %s, %s)", (candidate, jid, notes, source))
    return jid


def _store_jd(conn, candidate, rec):
    """A JD Store row: the description of a job in the candidate's tracker (by Job ID)."""
    vals = {norm(h): as_text(v) for h, v in rec.items()}
    jid = conn.execute(
        """select j.id from candidates c join feed_jobs fj on fj.feed = c.feed join jobs j on j.id = fj.job and (j.owner is null or j.owner = c.id)
            where c.id = %s and upper(j.job_id) = upper(%s) order by fj.position limit 1""", (candidate, text(vals.get("job id")))).fetchone()
    if jid is None:
        return False
    extra = {k: v for k, v in vals.items() if k not in JD_COLS and v is not None}
    conn.execute("update jobs set jd_title = %s, description = %s, jd_extra = %s::jsonb, jd_seq = nextval('jd_seq') where id = %s",
                 (vals.get("job title"), vals.get("full job description"), json.dumps(extra), jid[0]))
    return True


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
        with conn.transaction():
            if conn.execute("select 1 from candidates where id = %s", (candidate,)).fetchone():
                raise Refused(f'The database already has a tracker for "{candidate}".')
            conn.execute("insert into feeds (id) values (%s) on conflict do nothing", (feed,))
            conn.execute("""insert into candidates (id, name, feed, tracker_name, master_columns, jd_columns, excluded_columns)
                            values (%s, %s, %s, %s, %s, %s, %s)""",
                         (candidate, name or candidate, feed, os.path.basename(path), [as_text(h) for h in mh],
                          [as_text(h) for h in jh], [as_text(h) for h in eh]))
            mhm = header_map(mh)
            n = 0
            for r in mrows:
                vals = {k: as_text(r[i]) if i < len(r) else None for k, i in mhm.items()}
                if not text(vals.get("job id")):
                    continue
                # the job's own columns to the job; what the candidate did (status, dates, corrections, Notes) to their row
                shared = {k: v for k, v in vals.items() if k not in CAND_COLS and k != NOTES}
                cand = {k: v for k, v in vals.items() if k in CAND_COLS}
                _insert_job(conn, candidate, feed, shared, cand_vals=cand, notes=vals.get(NOTES), source=source)
                n += 1
            jd = sum(_store_jd(conn, candidate, dict(zip(jh, r))) for r in jrows if any(v is not None for v in r))
            ex = 0
            for r in erows:
                if any(v is not None for v in r):
                    conn.execute('insert into excluded_jobs (candidate, "values") values (%s, %s::jsonb)',
                                 (candidate, json.dumps({norm(h): as_text(r[i]) for i, h in enumerate(eh) if norm(h) and i < len(r) and r[i] is not None})))
                    ex += 1
        return {"jobs": n, "descriptions": jd, "excluded": ex}
    finally:
        wb.close()


def main(argv):
    import argparse
    p = argparse.ArgumentParser(prog="tracker_store_db.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("import")
    s.add_argument("workbook")
    s.add_argument("--candidate", required=True)
    s.add_argument("--name")
    s.add_argument("--feed")
    a = p.parse_args(argv)
    try:
        conn = connect()
        n = import_workbook(conn, a.workbook, a.candidate, name=a.name, feed=a.feed)
        print(f"Imported {n['jobs']} job(s), {n['descriptions']} description(s) and {n['excluded']} excluded row(s) as db:{a.candidate}.")
        return 0
    except Refused as e:
        print("REFUSED: " + str(e))
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
