"""Tests for the tracker storage layer (tracker_store.py, migration Phase 1): the reads and writes the commands make, run on every
storage implementation the machine has. Excel always runs; the database runs when TRACKER_TEST_DATABASE_URL names a Postgres database
the tests may fill (see test_golden.py). Offline, temporary folders and a throwaway schema only; synthetic data from golden/fixtures.py.

  python Tools/tests/test_store.py      prints "all tests passed" (and which implementations ran)
"""
import datetime as _real, os, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(HERE, "golden"))
import tracker_tool as T
import tracker_store as S
import fixtures as F

FAIL = []


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


def excel_target(d):
    return F.build_tracker(T, d)


import db_backend  # noqa: E402  (golden/db_backend.py: the database side of the tests, skipped without a test database)

BACKENDS = {"excel": excel_target}
DB_SKIPPED = db_backend.why_not()
if not DB_SKIPPED:
    BACKENDS["db"] = db_backend.target


def refused(fn):
    try:
        fn()
    except S.Refused as e:
        return str(e)
    return None


def master(st):
    head, it = st.table(S.MASTER)
    return list(head), [list(r) for r in it]


def test_read(kind, make):
    with tempfile.TemporaryDirectory() as d:
        st = S.open_store(make(d))
        head, rows = master(st)
        check(f"{kind}: header in template order", head[:3] == ["Job ID", "Priority", "Source Portal"], head[:3])
        ids = [r[0] for r in rows]
        check(f"{kind}: rows in tracker order", ids[:3] == ["JOB-1001", "JOB-1002", "JOB-1003"] and len(ids) == len(F.ROWS), ids)
        check(f"{kind}: rows as long as the header", all(len(r) == len(head) for r in rows))
        jh, jit = st.table(S.JDS)
        jd = {r[0]: r[2] for r in jit}
        check(f"{kind}: JD Store", list(jh)[:3] == ["Job ID", "Job Title", "Full Job Description"]
              and jd.get("JOB-1003") == "Synthetic description for JOB-1003: cloud platform work.", jd.get("JOB-1003"))
        eh, eit = st.table(S.EXCL)
        check(f"{kind}: Excluded Jobs", len(list(eit)) == len(F.EXCLUDED))
        check(f"{kind}: has_sheet", st.has_sheet(S.MASTER) and not st.has_sheet("No Such Sheet"))
        check(f"{kind}: missing sheet refused", refused(lambda: st.table("No Such Sheet")) == 'The workbook has no "No Such Sheet" sheet.')
        check(f"{kind}: label names the tracker", st.label == "Master Job Tracker - Golden_Test.xlsx", st.label)
        st.close()


def test_write_round_trip(kind, make):
    with tempfile.TemporaryDirectory() as d:
        target = make(d)
        st = S.open_store(target, write=True)
        k = st.find("job-1004")
        check(f"{kind}: find ignores case", k is not None)
        check(f"{kind}: find unknown job", st.find("JOB-9999") is None)
        check(f"{kind}: get", st.get(k, "Pipeline Status") == "EMAIL DRAFTED", st.get(k, "Pipeline Status"))
        check(f"{kind}: get refuses an unknown column", refused(lambda: st.get(k, "No Such Column")) == 'The "Master Tracker" sheet has no "No Such Column" column.')
        st.set(k, "Follow-Up Date", "2026-11-20")
        st.set(k, "Resume Path", "https://example.com/r", link="https://example.com/r")
        st.append_note(k, "2026-11-18: first")
        st.append_note(k, "2026-11-18: second")
        check(f"{kind}: reads see unsaved writes", st.get(k, "Follow-Up Date") == "2026-11-20")
        st.save()
        row = st.saved_row(k)
        hm = T.header_map(st.columns())
        notes = row[hm["notes"]]
        check(f"{kind}: saved value", row[hm["follow-up date"]] == "2026-11-20", row[hm["follow-up date"]])
        check(f"{kind}: notes appended after a blank line", notes.endswith("abc1004\n\n2026-11-18: first\n\n2026-11-18: second"), notes)
        both = st.saved_rows([k, st.find("JOB-1001")])
        check(f"{kind}: saved_rows reads several rows at once", both[k] == row and both[st.find("JOB-1001")][0] == "JOB-1001")
        check(f"{kind}: nobody else saved", not st.changed_since_open())
        st.close()
        st = S.open_store(target)
        _, rows = master(st)
        check(f"{kind}: a new reader sees the save", any(r[0] == "JOB-1004" and r[hm["follow-up date"]] == "2026-11-20" for r in rows))
        st.close()


def test_columns_and_rows(kind, make):
    with tempfile.TemporaryDirectory() as d:
        target = make(d)
        st = S.open_store(target, write=True)
        n = len([h for h in st.columns() if h])
        col, added = st.ensure_column("Resume Created Date", 18)
        check(f"{kind}: column added at the end", (col, added) == (n + 1, True), (col, added, n))
        check(f"{kind}: column added once", st.ensure_column("resume created date", 18) == (n + 1, False))
        k = st.find("JOB-1002")
        st.set(k, "Resume Created Date", "2026-11-18")
        added = st.append_rows(S.MASTER, [{"Job ID": "JOB-1050", "Job Title": "New job", "Job URL": "https://example.com/jobs/1050", "Notes": ""}])
        st.append_rows(S.JDS, [{"Job ID": "JOB-1050", "Job Title": "New job", "Full Job Description": "Feed text"}])
        excl = st.rows(S.EXCL)
        st.delete_rows(S.EXCL, [excl[0][0], excl[1][0]])
        st.save()
        st.close()
        st = S.open_store(target)
        head, rows = master(st)
        hm = T.header_map(head)
        check(f"{kind}: new column saved", head[n] == "Resume Created Date" and rows[1][n] == "2026-11-18", head[n:])
        check(f"{kind}: row appended last", rows[-1][0] == "JOB-1050" and rows[-1][hm["job title"]] == "New job"
              and rows[-1][hm["notes"]] is None, rows[-1][:5])
        check(f"{kind}: JD appended", [r[2] for r in st.table(S.JDS)[1] if r[0] == "JOB-1050"] == ["Feed text"])
        left = [r[S.header_map(st.table(S.EXCL)[0])["job title"]] for r in st.table(S.EXCL)[1]]
        check(f"{kind}: excluded rows deleted", left == ["Latest run's excluded job"], left)
        st.close()


def test_state_and_unchanged(kind, make):
    with tempfile.TemporaryDirectory() as d:
        target = make(d)
        st = S.open_store(target)
        check(f"{kind}: no state yet", st.load_state("sendcheck") is None)
        st.save_state("sendcheck", {"checked": {"JOB-1004": "2026-11-18"}})
        again = S.open_store(target)
        check(f"{kind}: state kept", again.load_state("sendcheck") == {"checked": {"JOB-1004": "2026-11-18"}})
        again.close()
        check(f"{kind}: changed long ago", not st.unchanged_since(1, "JOB-1001"))
        check(f"{kind}: unchanged since now", st.unchanged_since(time.time() + 0.5, "JOB-1001") or kind != "excel")
        st.close()


def test_same_rules_as_tracker_tool(kind, make):
    check("retired statuses leave the dropdowns", set(S.RETIRED_STATUS_NAMES) == set(T.RETIRED_STATUSES), S.RETIRED_STATUS_NAMES)
    check("the Refused tracker_tool raises is the store's", T.Refused is S.Refused)


def test_database_only(kind, make):
    if kind != "db":
        return
    with tempfile.TemporaryDirectory() as d:
        target = make(d)
        a, b = S.open_store(target, write=True, source="test a"), S.open_store(target, write=True, source="test b")
        ka, kb = a.find("JOB-1002"), b.find("JOB-1002")
        check("db: a job the candidate never acted on has version 0 or more", a.version(ka) >= 0)
        a.set(ka, "Follow-Up Date", "2026-11-20")
        a.save()
        b.set(kb, "Follow-Up Date", "2026-11-25")
        b.append_note(kb, "2026-11-18: from b")
        msg = refused(b.save)
        check("db: a save based on an older version is refused", msg and "changed by someone else" in msg, msg)
        try:
            b.save()
        except S.Conflict as e:
            check("db: the refusal carries the job as it is now", e.current.get("Follow-Up Date") == "2026-11-20", e.current)
        c = S.open_store(target, write=True)
        kc = c.find("JOB-1002")
        check("db: nothing of the refused save was written", c.get(kc, "Follow-Up Date") == "2026-11-20"
              and "from b" not in (c.get(kc, "Notes") or ""), c.get(kc, "Notes"))
        check("db: Notes are only added to", refused(lambda: c.set(c.find("JOB-1001"), "Notes", "something else")) == "Notes are only added to in the database; earlier notes are never replaced.")
        check("db: a job that changed after a time is not unchanged", not c.unchanged_since(time.time() - 3600, "JOB-1002")
              and c.unchanged_since(time.time() + 5, "JOB-1002"))
        log = c.conn.execute("select field, old_value, new_value, source from events where job = %s order by id", (kc,)).fetchall()
        check("db: each change is logged with who made it", log == [("Follow-Up Date", None, "2026-11-20", "test a")], log)
        for st in (a, b, c):
            st.close()
        S.close_all()


def test_database_exact_unchanged_since(kind, make):
    """The database's "unchanged since" is exact (its times come from the same database; the one-second margin was for Excel's file
    times), and it holds until the save: a change landing between the check and the save makes the save refuse, instead of the edit
    loading that change and writing over it (Phase 3 pre-merge review F4)."""
    if kind != "db":
        return
    with tempfile.TemporaryDirectory() as d:
        target = make(d)

        def changed_at(st, job):
            return st.conn.execute("""select extract(epoch from cj.updated_at)::float8 from candidate_jobs cj join jobs j on j.id = cj.job
                                       where cj.candidate = %s and upper(j.job_id) = %s""", (st.candidate, job)).fetchone()[0]

        def change(job, value):
            w = S.open_store(target, write=True, source="someone else")
            w.set(w.find(job), "Follow-Up Date", value)
            w.save()
            w.close()
        change("JOB-1003", "2026-12-01")
        r = S.open_store(target)
        t = changed_at(r, "JOB-1003")
        change("JOB-1003", "2026-12-02")  # well within a second of t
        check("db: a change within a second after the time is caught", not r.unchanged_since(t, "JOB-1003"), t)
        r.close()

        change("JOB-1004", "2026-12-01")
        e = S.open_store(target, write=True, source="the portal")
        t = changed_at(e, "JOB-1004")
        check("db: unchanged at the check", e.unchanged_since(t, "JOB-1004"))
        change("JOB-1004", "2026-12-03")  # lands after the check, before the edit reads the job
        k = e.find("JOB-1004")
        e.set(k, "Follow-Up Date", "2026-12-09")
        msg = refused(e.save)
        check("db: a change between the check and the save makes the save refuse", msg and "changed by someone else" in msg, msg)
        c = S.open_store(target)
        check("db: and the other change stands", c.get(c.find("JOB-1004"), "Follow-Up Date") == "2026-12-03")
        c.close()
        e.close()

        g = S.open_store(target, write=True)
        k = g.find("JOB-1005")
        g.set(k, "Follow-Up Date", "2026-12-10")
        g.save()  # no check asked: saves as always
        check("db: without a check, a save is as before", S.open_store(target).get(S.open_store(target).find("JOB-1005"), "Follow-Up Date") == "2026-12-10")
        g.close()
        S.close_all()


def test_database_review_fixes(kind, make):
    if kind != "db":
        return
    with tempfile.TemporaryDirectory() as d:
        target = make(d)
        # 4: a store closes its own connection, and only that
        a, b = S.open_store(target), S.open_store(target)
        a.close()
        check("db: close() closes the store's own connection", a.conn.closed and not b.conn.closed)
        b.close()
        # 5: two writers adding different columns at the same time keep both
        a, b = S.open_store(target, write=True), S.open_store(target, write=True)
        a.ensure_column("Column A", 18)
        b.ensure_column("Column B", 18)
        a.save()
        b.save()
        cols = S.open_store(target).columns()
        check("db: concurrent column adds keep both", "Column A" in cols and "Column B" in cols, cols[-3:])
        # 6: the change log has added rows, deleted Excluded Jobs rows and added columns; a set to the same value changes nothing
        c = S.open_store(target, write=True, source="test c")
        k = c.find("JOB-1004")
        v0 = c.version(k)
        c.set(k, "Pipeline Status", c.get(k, "Pipeline Status"))
        c.save()
        same = S.open_store(target, write=True)
        check("db: a set to the same value does not bump the version", same.version(same.find("JOB-1004")) == v0, (v0, same.version(same.find("JOB-1004"))))
        c.append_rows(S.MASTER, [{"Job ID": "JOB-1060", "Job Title": "Added"}])
        c.delete_rows(S.EXCL, [c.rows(S.EXCL)[0][0]])
        c.save()
        log = [r[0] for r in c.conn.execute("select field from events where source = 'test c' order by id").fetchall()]
        check("db: the log has the added row and the deleted Excluded Jobs row, and no same-value set",
              "Pipeline Status" not in log and "row added" in log and "Excluded Jobs row deleted" in log, log)
        log = [r[0] for r in c.conn.execute("select field from events where field = 'column added'").fetchall()]
        check("db: the log has the added columns", len(log) == 2, log)
        # 7: database errors are refusals with a plain message, not tracebacks
        e = S.open_store(target, write=True)
        e.conn.close()
        msg = refused(lambda: e.table(S.MASTER))
        check("db: a lost connection is a refusal", msg is not None and "database" in msg, msg)
        f = S.open_store(target, write=True)
        f.append_rows(S.MASTER, [{"Job ID": "JOB-1060", "Job Title": "Again"}])  # the same job added twice to the same feed
        g = S.open_store(target, write=True)
        g.set(g.find("JOB-1003"), "Follow-Up Date", "2026-12-01")
        g.conn.close()
        msg = refused(g.save)
        check("db: a failed save is a refusal saying nothing was changed", msg is not None and "Nothing was changed" in msg, msg)
        for st in (c, same, f):
            st.close()
        S.close_all()


def test_test_database_set_but_unreachable_fails(kind, make):
    """3: TRACKER_TEST_DATABASE_URL set but no database there: the run fails instead of saying "database skipped"."""
    if kind != "excel":
        return
    saved = os.environ.get("TRACKER_TEST_DATABASE_URL")
    os.environ["TRACKER_TEST_DATABASE_URL"] = "postgresql://postgres@localhost:1/none"
    try:
        try:
            db_backend.why_not()
            outcome = "returned"
        except SystemExit as e:
            outcome = f"exit {e.code}"
    finally:
        if saved is None:
            os.environ.pop("TRACKER_TEST_DATABASE_URL", None)
        else:
            os.environ["TRACKER_TEST_DATABASE_URL"] = saved
    check("an unreachable test database fails the run", outcome.startswith("exit") and outcome != "exit 0", outcome)


def test_database_candidates_keep_their_own_values(kind, make):
    """Two candidates' workbooks hold the same shared jobs with different values. Each must read back exactly their own workbook, and the
    second import must not change what the first candidate sees (the job, its custom columns, Notes and JD are shared rows)."""
    if kind != "db":
        return
    import openpyxl
    with tempfile.TemporaryDirectory() as d:
        a_path = F.build_tracker(T, d, name="Cand A")
        b_path = F.build_tracker(T, os.path.join(d, "b") if os.makedirs(os.path.join(d, "b")) is None else d, name="Cand B")
        for p, flag in ((a_path, "A"), (b_path, "B")):  # a custom column both trackers have, with different values
            wb = openpyxl.load_workbook(p)
            ws = wb[S.MASTER]
            ws.cell(1, ws.max_column + 1).value = "Custom Column"
            col = ws.max_column
            for r in range(2, ws.max_row + 1):
                ws.cell(r, col).value = f"{flag} {r}"
            wb.save(p)
        wb = openpyxl.load_workbook(b_path)  # B's own values for shared jobs, a different JD, a JD B lacks, empty cells A has filled
        ws, jd = wb[S.MASTER], wb[S.JDS]
        head = [c.value for c in ws[1]]
        cell = lambda r, h: ws.cell(r, head.index(h) + 1)
        cell(3, "Hourly Rate").value, cell(3, "Red Flags").value, cell(3, "Verification Notes").value = "$99/hr", "B flag", "B checked"
        cell(4, "Seniority").value, cell(5, "Priority").value, cell(4, "Notes").value = None, "Tier 9", "B's own note"
        jd.cell(3, 3).value = "B's description"
        jd.delete_rows(4)
        wb.save(b_path)
        a = db_backend.load(a_path, "cand_a")
        a_before = db_backend.snapshot(a, lambda v, _: v, d)
        b = db_backend.load(b_path, "cand_b", fresh=False)
        check("db: the second candidate reads back exactly their own workbook", db_backend.snapshot(b, lambda v, _: v, d) == db_backend.workbook_data(b_path),
              {k: v for k, v in db_backend.snapshot(b, lambda v, _: v, d).items() if db_backend.workbook_data(b_path).get(k) != v})
        check("db: the first candidate still reads back exactly their own workbook", db_backend.snapshot(a, lambda v, _: v, d) == a_before,
              {k: v for k, v in db_backend.snapshot(a, lambda v, _: v, d).items() if a_before.get(k) != v})
        S.close_all()


def test_excel_reads_use_tracker_tools_open_read(kind, make):
    """The publisher's status page replaces tracker_tool.open_read to cache parsed workbooks (candidate_status.cache_reads); the read
    commands must still go through it."""
    if kind != "excel":
        return
    with tempfile.TemporaryDirectory() as d:
        target = make(d)
        real, seen = T.open_read, []
        T.open_read = lambda p: seen.append(p) or real(p)
        try:
            rc, out = F.run(T, d, "summary", target)
        finally:
            T.open_read = real
        check("excel: read commands open the workbook through tracker_tool.open_read", rc == 0 and seen == [target], (rc, seen, out[:200]))
        S.close_all()


def test_close_closes_only_its_own(kind, make):
    with tempfile.TemporaryDirectory() as d:
        target = make(d)
        a, b = S.open_store(target), S.open_store(target)
        a.table(S.MASTER)
        b.table(S.MASTER)
        a.close()
        try:
            rows = len(list(b.table(S.MASTER)[1]))
        except Exception as e:  # noqa: BLE001
            rows = f"{type(e).__name__}: {e}"
        check(f"{kind}: closing one store leaves another open", rows == len(F.ROWS), rows)
        b.close()
        S.close_all()


def test_excel_only(kind, make):
    if kind != "excel":
        return
    with tempfile.TemporaryDirectory() as d:
        target = make(d)
        st = S.open_store(target, write=True)
        st.columns()
        later = time.time() + 5
        os.utime(target, (later, later))
        check("excel: a save by someone else after opening is seen", st.changed_since_open())
        st.close()
        missing = os.path.join(d, "none.xlsx")
        check("excel: missing file refused", refused(lambda: S.open_store(missing)) == f"File not found: {missing}")
        check("excel: missing file refused for writing", refused(lambda: S.open_store(missing, write=True)) == f"File not found: {missing}")
        seen = []
        st = S.open_store(target, write=True, guard=lambda p: seen.append(p), saver=lambda wb, p: seen.append("saved"))
        st.save()
        check("excel: guard and saver can be given (Dice keeps its own)", seen == [target, "saved"], seen)
        check("excel: workbook handed to Excel-only upkeep", st.workbook is not None)
        st.close()


if __name__ == "__main__":
    for kind, make in BACKENDS.items():
        real_dt = T.dt
        T.dt = F.fixed_datetime_module()
        try:
            for name, fn in list(globals().items()):
                if name.startswith("test_") and callable(fn):
                    fn(kind, make)
        finally:
            T.dt = real_dt
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed (" + ", ".join(BACKENDS) + (f"; database skipped: {DB_SKIPPED}" if DB_SKIPPED else "") + ")")
