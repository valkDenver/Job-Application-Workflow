"""Round-trip tests for the database tracker (migration Phase 2): a workbook imported into the database and exported back is the same
workbook, cell for cell (the golden tests' snapshot of the Master Tracker, JD Store and Excluded Jobs), and every golden case run on
the exported workbook gives the expected results, so going back to Excel loses nothing. Also compare_workbook (the check after an
import), the export's refusals, and that a database tracker names its candidate on its connection (app.candidate, for row-level
security). Needs TRACKER_TEST_DATABASE_URL (see golden/db_backend.py); skipped without it, and says so.

  python Tools/tests/test_roundtrip.py      prints "all tests passed"
"""
import json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(HERE, "golden"))
sys.path.insert(0, HERE)
import openpyxl
import tracker_tool as T
import tracker_store as S
import fixtures as F
import db_backend as DB
import test_golden as G

FAIL = []


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:700] if detail else ""))


def db():
    import tracker_store_db as D
    return D, D.connect()


def roundtrip(d, **kinds):
    """The fixture (kinds: more, retired, empty) -> database -> exported over the same path. Returns (path, snapshot before)."""
    D, conn = db()
    try:
        t = F.build_tracker(T, d, **kinds)
        before = DB.workbook_data(t, G.cell_text, d)
        DB.load(t)
        os.remove(t)
        D.export_workbook(conn, DB.CANDIDATE, t)
        return t, before
    finally:
        conn.close()


def test_export_identical():
    for kinds in ({}, {"more": True}, {"retired": True}, {"empty": True}):
        with tempfile.TemporaryDirectory() as d:
            t, before = roundtrip(d, **kinds)
            after = DB.workbook_data(t, G.cell_text, d)
            check(f"import then export is identical {kinds}", after == before, G.changes(before, after))


def test_export_keeps_text_and_links():
    with tempfile.TemporaryDirectory() as d:
        D, conn = db()
        try:
            t = F.build_tracker(T, d)
            wb = openpyxl.load_workbook(t)
            ws = wb[T.MASTER]
            hm = T.header_map([c.value for c in ws[1]])
            ws.cell(2, hm["notes"] + 1).value = "=HYPERLINK(\"https://example.com\")"  # text that looks like a formula stays text
            ws.cell(2, hm["notes"] + 1).data_type = "s"
            wb.save(t)
            DB.load(t)
            out = os.path.join(d, "export.xlsx")
            D.export_workbook(conn, DB.CANDIDATE, out)
            wb = openpyxl.load_workbook(out)
            ws = wb[T.MASTER]
            c = ws.cell(2, hm["notes"] + 1)
            check("a value starting with = is exported as text", c.data_type == "s" and c.value.startswith("=HYPERLINK"), (c.data_type, c.value))
            u = ws.cell(2, hm["job url"] + 1)
            check("Job URL keeps its link", u.hyperlink is not None and u.hyperlink.target == u.value, u.hyperlink)
        finally:
            conn.close()


def test_export_refuses_existing_file():
    with tempfile.TemporaryDirectory() as d:
        D, conn = db()
        try:
            t = F.build_tracker(T, d)
            DB.load(t)
            try:
                D.export_workbook(conn, DB.CANDIDATE, t)
                check("export refuses to overwrite a file", False)
            except S.Refused as e:
                check("export refuses to overwrite a file", "already exists" in str(e), e)
            try:
                D.export_tables(conn, "nobody")
                check("export of an unknown candidate refused", False)
            except S.Refused as e:
                check("export of an unknown candidate refused", 'No tracker in the database for "nobody"' in str(e), e)
        finally:
            conn.close()


def test_export_tables_are_json():
    with tempfile.TemporaryDirectory() as d:
        D, conn = db()
        try:
            DB.load(F.build_tracker(T, d))
            tables = D.export_tables(conn, DB.CANDIDATE)
            again = json.loads(json.dumps(tables))
            check("export_tables is plain JSON", again == tables)
            check("export_tables has the three data sheets", sorted(tables["sheets"]) == sorted(DB.DATA_SHEETS), sorted(tables["sheets"]))
            out = os.path.join(d, "from-json.xlsx")
            D.write_workbook(again, out)  # what the owner's PC does with the server's answer
            direct = os.path.join(d, "direct.xlsx")
            D.export_workbook(conn, DB.CANDIDATE, direct)
            check("write_workbook from JSON gives the same workbook as export_workbook",
                  DB.workbook_data(out, G.cell_text, d) == DB.workbook_data(direct, G.cell_text, d))
            check("export_tables names the tracker", tables["name"].startswith("Master Job Tracker - "), tables.get("name"))
        finally:
            conn.close()


def test_compare():
    with tempfile.TemporaryDirectory() as d:
        D, conn = db()
        try:
            t = F.build_tracker(T, d, more=True)
            DB.load(t)
            check("compare: clean after import", D.compare_workbook(conn, DB.CANDIDATE, t) == [], D.compare_workbook(conn, DB.CANDIDATE, t))
            wb = openpyxl.load_workbook(t)
            ws = wb[T.MASTER]
            hm = T.header_map([c.value for c in ws[1]])
            ws.cell(3, hm["company"] + 1).value = "Changed Client Inc"
            ws.append([None] * 3 + ["a value in a row without a Job ID"])
            wb.save(t)
            diff = D.compare_workbook(conn, DB.CANDIDATE, t)
            check("compare: names the changed cell", any("Master Tracker row 3" in x and "Company" in x and "Changed Client Inc" in x for x in diff), diff)
            check("compare: names the row the import leaves out", any("row" in x and "a value in a row without a Job ID" in x for x in diff), diff)
            check("compare: nothing else", len(diff) == 2, diff)
        finally:
            conn.close()


def test_app_candidate_set():
    with tempfile.TemporaryDirectory() as d:
        DB.load(F.build_tracker(T, d))
        st = S.open_store("db:" + DB.CANDIDATE)
        try:
            got = st.conn.execute("select current_setting('app.candidate', true)").fetchone()[0]
            check("a database tracker sets app.candidate on its connection", got == DB.CANDIDATE, got)
        finally:
            st.close()
            S.close_all()


def test_partial_loading():
    """A write command loads only the job it changes; loading every row later keeps that change; a column added in the session is
    empty in rows loaded after it; table(job=) reads only that job."""
    with tempfile.TemporaryDirectory() as d:
        DB.load(F.build_tracker(T, d))
    st =S.open_store("db:" + DB.CANDIDATE, write=True)
    try:
        st.conn.execute("update jobs set extra = extra || '{\"brand new\": \"from the feed\"}'::jsonb where job_id = 'JOB-1004'")
        k = st.find("job-1003")
        check("find loads just that job", st._rows is not None and len(st._rows) == 1 and not st._all, len(st._rows or []))
        st.set(k, "Follow-Up Date", "2026-12-01")
        st.ensure_column("Brand New", 20)
        k4 = st.find("JOB-1004")
        check("a column added in the session is empty in a row loaded after it", st.get(k4, "Brand New") is None, st.get(k4, "Brand New"))
        rows = dict(st.rows())
        check("loading every row keeps the change made before", rows[k][st.columns().index("Follow-Up Date")] == "2026-12-01")
        check("and every row is there", len(rows) == 13, len(rows))
        st.save()
        check("saved", st.saved_row(k)[st.columns().index("Follow-Up Date")] == "2026-12-01")
        check("find of a job not in the tracker", st.find("JOB-9999") is None)
    finally:
        st.close()
        S.close_all()
    rd = S.open_store("db:" + DB.CANDIDATE)
    try:
        head, it = rd.table(S.MASTER, job="JOB-1005")
        got = list(it)
        check("table(job=) reads only that job", len(got) == 1 and got[0][list(head).index("Job ID")] == "JOB-1005", got)
        jh, jit = rd.table(S.JDS, job="job-1005")
        check("the JD Store too", [r[0] for r in jit] == ["JOB-1005"])
    finally:
        rd.close()
        S.close_all()


def test_golden_on_export():
    """Every golden case (except the workbook-only ones) on a workbook that went through the database and back."""
    with open(G.EXPECTED, encoding="utf-8") as f:
        expected = json.load(f)
    D, conn = db()
    n = 0
    real_dt = T.dt
    try:
        for name, args in G.CASES:
            if name in G.EXCEL_ONLY:
                continue
            T.dt = F.fixed_datetime_module()
            try:
                with tempfile.TemporaryDirectory() as d:
                    t = F.build_tracker(T, d, empty=name in G.EMPTY_TRACKER_CASES, retired=name in G.RETIRED_CASES,
                                        more=name in G.MORE_CASES)
                    feed = F.build_feed(T, d)
                    DB.load(t)
                    os.remove(t)
                    D.export_workbook(conn, DB.CANDIDATE, t)
                    argv = [a.replace("{T}", t).replace("{F}", feed).replace("{RESUME_DIR}", os.path.join(d, F.RESUME_DIR)).replace("{D}", d)
                            for a in args]
                    before = G.snapshot(t, d)
                    rc, out = F.run(T, d, *argv)
                    got = {"rc": rc, "out": G.norm_out(out, d), "changes": G.changes(before, G.snapshot(t, d))}
            finally:
                T.dt = real_dt
            got = json.loads(json.dumps(got))
            e = expected[name]
            if got != e:
                diff = [f"{k}: expected {e.get(k)!r} got {got.get(k)!r}" for k in sorted(set(e) | set(got)) if e.get(k) != got.get(k)]
                FAIL.append(f"golden on the export: {name}: " + "\n    ".join(x[:600] for x in diff))
            n += 1
    finally:
        conn.close()
    check("golden on the export ran every case", n == len(G.CASES) - len(G.EXCEL_ONLY), n)


def main():
    why = DB.why_not()
    if why:
        print(f"SKIPPED: {why}")
        return 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                import traceback
                FAIL.append(f"{name}: {type(e).__name__}: {e}\n{traceback.format_exc()[-900:]}")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
