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
    """'' when the database runs can go; else why they are skipped."""
    if not os.environ.get("TRACKER_TEST_DATABASE_URL"):
        return "TRACKER_TEST_DATABASE_URL not set"
    try:
        import psycopg  # noqa: F401
    except ImportError:
        return "psycopg not installed"
    try:
        reset()
    except Exception as e:  # noqa: BLE001
        return f"test database not reachable ({type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else ''})"
    return ""


def available():
    return not why_not()


def reset():
    """A fresh, empty schema, and the storage layer pointed at it."""
    import psycopg
    with psycopg.connect(os.environ["TRACKER_TEST_DATABASE_URL"], autocommit=True) as conn:
        conn.execute(f"drop schema if exists {SCHEMA} cascade")
        conn.execute(f"create schema {SCHEMA}")
    os.environ["TRACKER_DATABASE_URL"] = url()


def load(path, candidate=CANDIDATE):
    """The workbook at path copied into a fresh schema as db:<candidate>. Returns that target."""
    import tracker_store_db as D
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
