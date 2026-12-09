"""Tests for Resume Created Date: the first time a job's Resume Path is set (set, as Module 03 and the batch run do, or edit, as the
viewer does) the tool fills Resume Created Date with that day and keeps it when the path changes later; add-columns adds the column;
report counts a resume on that date. Offline, temporary folders.

  python Tools/tests/test_resume_date.py      prints "all tests passed"
"""
import contextlib, datetime as dt, io, os, sys, tempfile
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import openpyxl
import tracker_tool as T

FAIL = []
TODAY = dt.date.today().isoformat()


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


def run(d, *args):
    saved = T.TRACKER_TXT
    T.TRACKER_TXT = os.path.join(d, "tracker_path.txt")
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = T.main(list(args))
    finally:
        T.TRACKER_TXT = saved
    return rc, buf.getvalue()


def make(d, drop_column=True):
    run(d, "init", "--name", "Res Test", "--folder", d)
    p = os.path.join(d, "Master Job Tracker - Res_Test.xlsx")
    wb = openpyxl.load_workbook(p)
    ws = wb[T.MASTER]
    head = [c.value for c in ws[1]]
    if drop_column and T.RESUME_DATE_COL in head:  # an older tracker: the column is added when it is first needed
        ws.delete_cols(head.index(T.RESUME_DATE_COL) + 1)
        head = [c.value for c in ws[1]]
    for i, jid in enumerate(("JOB-1001", "JOB-1002", "JOB-1003"), 2):
        ws.cell(i, head.index("Job ID") + 1).value = jid
        ws.cell(i, head.index("Pipeline Status") + 1).value = "RESUME NEEDED"
    wb.save(p)
    return p


def value(p, jid, col):
    ws = openpyxl.load_workbook(p)[T.MASTER]
    rows = list(ws.iter_rows(values_only=True))
    hm = {T.norm(h): i for i, h in enumerate(rows[0]) if h}
    if T.norm(col) not in hm:
        return "(no column)"
    r = next(r for r in rows[1:] if r[hm[T.norm("Job ID")]] == jid)
    return T.text(r[hm[T.norm(col)]])


def test_resume_date():
    with tempfile.TemporaryDirectory() as d:
        p = make(d)
        check("an older tracker has no column yet", value(p, "JOB-1001", T.RESUME_DATE_COL) == "(no column)")
        folder = os.path.join(d, "Resumes", "Okta")
        os.makedirs(folder)
        open(os.path.join(folder, "Me_Okta.docx"), "w").close()
        rc, o = run(d, "set", p, "JOB-1001", "--set", "Resume Filename=Me_Okta.docx", "--set", f"Resume Path={folder}",
                    "--set", "Pipeline Status=RESUME CREATED")
        check("set runs", rc == 0, o)
        check("set fills the resume's day", value(p, "JOB-1001", T.RESUME_DATE_COL) == TODAY, o)
        # a later path change keeps the first day
        wb = openpyxl.load_workbook(p); ws = wb[T.MASTER]; head = [c.value for c in ws[1]]
        ws.cell(2, head.index(T.RESUME_DATE_COL) + 1).value = "2026-11-02"; wb.save(p)
        other = os.path.join(d, "Resumes", "Okta2"); os.makedirs(other)
        open(os.path.join(other, "Me_Okta.docx"), "w").close()
        rc, o = run(d, "set", p, "JOB-1001", "--set", f"Resume Path={other}")
        check("a later path keeps the first day", value(p, "JOB-1001", T.RESUME_DATE_COL) == "2026-11-02", (rc, o))
        # edit (the viewer's Paste next to Resume path)
        rc, o = run(d, "edit", p, "JOB-1002", "--set", f"Resume Path={folder}")
        check("edit fills the resume's day", rc == 0 and value(p, "JOB-1002", T.RESUME_DATE_COL) == TODAY, o)
        rc, o = run(d, "edit", p, "JOB-1003", "--set", "Follow-Up Date=2026-12-01")
        check("no path, no day", value(p, "JOB-1003", T.RESUME_DATE_COL) == "", o)
        # the report counts the resume on its day
        n = T.activity(p, dt.date.fromisoformat(TODAY), dt.date.fromisoformat(TODAY))
        T.close_all()  # the report keeps its read-only workbook open until the command ends
        check("report counts resumes made today", n["resumes_new"] + n["resumes_reused"] == 1, n)
    with tempfile.TemporaryDirectory() as d:
        p = make(d)
        rc, o = run(d, "add-columns", p)
        check("add-columns adds the column", rc == 0 and value(p, "JOB-1001", T.RESUME_DATE_COL) == "" and T.RESUME_DATE_COL in o, o)


if __name__ == "__main__":
    test_resume_date()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        sys.exit(1)
    print("all tests passed")
