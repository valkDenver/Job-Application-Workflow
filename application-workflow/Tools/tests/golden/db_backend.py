"""The database side of the golden and storage tests: a throwaway schema in the Postgres database TRACKER_TEST_DATABASE_URL names
(postgresql://... of a local test database; never a real one: every run drops and recreates the schema "tracker_golden" in it).
Without that variable, or without psycopg, the database runs are skipped and say so.

A case on the database: the fixture tracker is built as a workbook (fixtures.py), copied into a fresh schema with
tracker_store_db.import_workbook as candidate "golden", the command runs on "db:golden", and the data is read back as the same
"Sheet!row:Header" snapshot the workbook gives.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))

SCHEMA = "tracker_golden"
CANDIDATE = "golden"
DATA_SHEETS = ("Master Tracker", "JD Store", "Excluded Jobs")


def url():
    base = os.environ.get("TRACKER_TEST_DATABASE_URL", "")
    if not base:
        return ""
    return base + ("&" if "?" in base else "?") + f"options=-csearch_path%3D{SCHEMA}"


def why_not():
    """'' when the database runs can go; why they are skipped when TRACKER_TEST_DATABASE_URL is not set. When it is set but psycopg is
    missing or the database cannot be reached, the run stops with an error (SystemExit), so a broken setup never reads as "skipped"."""
    if not os.environ.get("TRACKER_TEST_DATABASE_URL"):
        return "TRACKER_TEST_DATABASE_URL not set"
    try:
        import psycopg  # noqa: F401
    except ImportError:
        raise SystemExit('TRACKER_TEST_DATABASE_URL is set but psycopg is not installed: pip install "psycopg[binary]"')
    try:
        reset()
    except Exception as e:  # noqa: BLE001
        first = (str(e).strip().splitlines() or [""])[0][:160]
        raise SystemExit(f"TRACKER_TEST_DATABASE_URL is set but the test database cannot be used ({type(e).__name__}: {first})")
    return ""


def available():
    return not why_not()


def reset():
    """A fresh, empty schema, and the storage layer pointed at it."""
    import psycopg
    with psycopg.connect(os.environ["TRACKER_TEST_DATABASE_URL"], autocommit=True, connect_timeout=5) as conn:
        conn.execute(f"drop schema if exists {SCHEMA} cascade")
        conn.execute(f"create schema {SCHEMA}")
    os.environ["TRACKER_DATABASE_URL"] = url()


def load(path, candidate=CANDIDATE, fresh=True):
    """The workbook at path copied into the test schema as db:<candidate> (fresh=True: an empty schema first). Returns that target."""
    import tracker_store_db as D
    if fresh:
        reset()
    conn = D.connect()
    try:
        D.import_workbook(conn, path, candidate)
    finally:
        conn.close()
    return "db:" + candidate


def target(d):
    """test_store.py's database backend: the fixture tracker, in the database."""
    import tracker_tool as T
    import fixtures as F
    return load(F.build_tracker(T, d))


def snapshot(target, cell_text, d):
    """{"Sheet!row:Header": value} of the database tracker, as test_golden.snapshot gives for a workbook's data sheets."""
    import tracker_store as S
    st = S.open_store(target)
    snap = {}
    try:
        for name in DATA_SHEETS:
            head, it = st.table(name)
            for i, h in enumerate(head, 1):
                if h is not None:
                    snap[f"{name}!1:{h}"] = cell_text(h, d)
            for r, vals in enumerate(it, 2):
                for i, v in enumerate(vals):
                    if v is None:
                        continue
                    h = head[i] if i < len(head) and head[i] else f"col{i + 1}"
                    snap[f"{name}!{r}:{h}"] = cell_text(v, d)
    finally:
        st.close()
        S.close_all()
    return snap


def workbook_data(path, cell_text=lambda v, d: v, d=""):
    """The same snapshot of a workbook's data sheets (filter and dropdown ranges left out), to compare with snapshot()."""
    import openpyxl
    wb = openpyxl.load_workbook(path)
    snap = {}
    try:
        for ws in wb.worksheets:
            if ws.title not in DATA_SHEETS:
                continue
            head = [c.value for c in ws[1]] if ws.max_row else []
            for row in ws.iter_rows():
                for c in row:
                    if c.value is not None:
                        h = head[c.column - 1] if c.column - 1 < len(head) and head[c.column - 1] else f"col{c.column}"
                        snap[f"{ws.title}!{c.row}:{h}"] = cell_text(c.value, d)
    finally:
        wb.close()
    return snap
