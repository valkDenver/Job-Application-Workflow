"""Tests for vendor calls as events (owner, 2026-12-02): `call` logs who called, the day and what was discussed as a Notes line and keeps
the first call's day in Vendor Call Date, without touching Pipeline Status; CALL READY and VENDOR CALLED are no longer statuses, and
extend-ranges brings an older tracker up to date (rows back to REVIEW, dropdown, Read Me, Dashboard). Offline, temporary folders.

  python Tools/tests/test_calls.py      prints "all tests passed"
"""
import contextlib, datetime as dt, io, json, os, sys, tempfile
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import openpyxl
import tracker_tool as T

FAIL = []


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


def tracker(d, rows):
    run(d, "init", "--name", "Call Test", "--folder", d)
    p = os.path.join(d, "Master Job Tracker - Call_Test.xlsx")
    wb = openpyxl.load_workbook(p)
    ws = wb[T.MASTER]
    head = [c.value for c in ws[1]]
    for i, row in enumerate(rows, 2):
        for k, v in row.items():
            ws.cell(i, head.index(k) + 1).value = v
    wb.save(p)
    return p


def value(p, job, col):
    ws = openpyxl.load_workbook(p)[T.MASTER]
    head = [c.value for c in ws[1]]
    for r in range(2, ws.max_row + 1):
        if ws.cell(r, 1).value == job:
            return ws.cell(r, head.index(col) + 1).value if col in head else None


def test_call_logs_an_event_and_never_a_status():
    today = dt.date.today()
    d1, d2 = (today - dt.timedelta(days=3)).isoformat(), (today - dt.timedelta(days=5)).isoformat()
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, [{"Job ID": "JOB-1001", "Job Title": "A", "Pipeline Status": "APPLIED", "Applied Date": d2}])
        rc, o = run(d, "call", p, "JOB-1001", "--note", "Rate 65 C2C, client is a bank")
        check("who called is required", rc == 2 and "--by" in o, o)
        rc, o = run(d, "call", p, "JOB-1001", "--by", "recruiter", "--note", "ok")
        check("a discussion note is required", rc == 2 and "discussed" in o, o)
        rc, o = run(d, "call", p, "JOB-1001", "--by", "me", "--date", (today + dt.timedelta(days=1)).isoformat(), "--note", "Rate 65 C2C, client is a bank")
        check("no call in the future", rc == 2, o)
        rc, o = run(d, "call", p, "JOB-1001", "--by", "recruiter", "--date", d1, "--note", "Rate 65 C2C,\nclient is a bank; submitting today")
        notes = value(p, "JOB-1001", "Notes") or ""
        check("call logged as a one-line note, status kept", rc == 0 and f"{d1}: Vendor call (recruiter called): Rate 65 C2C, client is a bank; submitting today" in notes
              and value(p, "JOB-1001", "Pipeline Status") == "APPLIED" and value(p, "JOB-1001", "Vendor Call Date") == d1, (o, notes))
        rc, o = run(d, "call", p, "JOB-1001", "--by", "me", "--note", "Followed up on the submission, interview Friday")
        check("a second call keeps the first day", value(p, "JOB-1001", "Vendor Call Date") == d1
              and "Vendor call (I called): Followed up" in (value(p, "JOB-1001", "Notes") or ""), o)
        rc, o = run(d, "call", p, "JOB-1001", "--by", "recruiter", "--date", d2, "--note", "An earlier call logged late")
        check("an earlier call becomes the first day", value(p, "JOB-1001", "Vendor Call Date") == d2, o)
        rc, o = run(d, "call", p, "JOB-1001", "--by", "recruiter", "--date", d2, "--note", "An earlier call logged late")
        check("the same call is not logged twice", "already logged" in o and (value(p, "JOB-1001", "Notes") or "").count("An earlier call") == 1, o)
        rc, o = run(d, "report", p, "--since", d2, "--until", today.isoformat(), "--json")
        check("every logged call counts", json.loads(o)["vendor_calls"] == 3, o)


def test_call_statuses_are_retired():
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, [{"Job ID": "JOB-1001", "Job Title": "A", "Pipeline Status": "REVIEW"},
                        {"Job ID": "JOB-1002", "Job Title": "B", "Pipeline Status": "REVIEW", "Vendor Call Date": "2026-11-20",
                         "Notes": "2026-11-20: Call claims: 8 years SAP FICO"},  # Module 02's older record of a call
                        {"Job ID": "JOB-1003", "Job Title": "C", "Pipeline Status": "REVIEW", "Vendor Call Date": "2026-11-20"}])  # typed in Excel
        for st in ("VENDOR CALLED", "CALL READY"):
            rc, o = run(d, "set", p, "JOB-1001", "--set", f"Pipeline Status={st}")
            check(f"set refuses {st}", rc == 2 and "not a Pipeline Status" in o, o)
            rc, o = run(d, "edit", p, "JOB-1001", "--set", f"Pipeline Status={st}")
            check(f"edit refuses {st}", rc == 2 and "not a Pipeline Status" in o, o)
        rc, o = run(d, "set", p, "JOB-1001", "--set", "Vendor Call Date=2026-11-20")
        check("set cannot write a call date", rc == 2 and "cannot be set" in o, o)
        rc, o = run(d, "edit", p, "JOB-1001", "--set", "Vendor Call Date=2026-11-20")
        check("edit cannot write a call date", rc == 2 and "cannot be edited" in o, o)
        rc, o = run(d, "report", p, "--since", "2026-11-20", "--until", "2026-11-20", "--json")
        check("an older recorded call counts once; a typed Vendor Call Date does not", json.loads(o)["vendor_calls"] == 1, o)


def test_extend_ranges_retires_the_call_statuses():
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, [{"Job ID": "JOB-1001", "Job Title": "A", "Pipeline Status": "CALL READY"},
                        {"Job ID": "JOB-1002", "Job Title": "B", "Pipeline Status": "VENDOR CALLED", "Vendor Call Date": "2026-11-20"},
                        {"Job ID": "JOB-1003", "Job Title": "C", "Pipeline Status": "APPLIED", "Applied Date": "2026-11-21"}])
        wb = openpyxl.load_workbook(p)  # make it look like a tracker from the older template
        ws = wb[T.MASTER]
        for dv in ws.data_validations.dataValidation:
            if "REVIEW" in (dv.formula1 or ""):
                dv.formula1 = '"REVIEW,SHORTLIST,CALL READY,VENDOR CALLED,RESUME NEEDED,RESUME CREATED,EMAIL DRAFTED,APPLIED,FOLLOW-UP,CLOSED,SKIPPED"'
        dash = wb["Dashboard"]
        rows = {T.text(dash.cell(r, 1).value): r for r in range(1, dash.max_row + 1)}
        dash.cell(rows[T.CALLS_LABEL], 1).value, dash.cell(rows[T.RECRUITER_CALLS_LABEL], 1).value = "Call Ready", "Vendor Called"
        dash.cell(rows[T.CALLS_LABEL], 2).value = "=0"
        for row in wb["Read Me"].iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("REVIEW (new jobs) > SHORTLIST"):
                    c.value = "REVIEW (new jobs) > SHORTLIST (optional, kept for later) > CALL READY > VENDOR CALLED > RESUME NEEDED > CLOSED."
        wb.save(p)
        old = openpyxl.load_workbook(p, read_only=True)
        check("setup sees the old Dashboard rows", len(T.old_dashboard_rows(old)) == 2)
        old.close()  # a read-only workbook keeps the file open until closed (Windows then cannot remove the folder)
        import setup_check
        msg = setup_check.check_tracker(p)
        check("setup says what the update will do to statuses", "CALL READY" in msg and "back to REVIEW" in msg and "extend-ranges" in msg
              and "Applied shrinks" not in msg, msg)
        rc, o = run(d, "extend-ranges", p)
        check("extend-ranges reports it", rc == 0 and "CALL READY moved to REVIEW" in o and "Jobs with a vendor call" in o, o)
        check("rows back to REVIEW with a note; others untouched", value(p, "JOB-1001", "Pipeline Status") == "REVIEW"
              and value(p, "JOB-1002", "Pipeline Status") == "REVIEW" and value(p, "JOB-1003", "Pipeline Status") == "APPLIED"
              and "Pipeline Status CALL READY retired" in (value(p, "JOB-1001", "Notes") or "")
              and value(p, "JOB-1002", "Vendor Call Date") == "2026-11-20")
        wb = openpyxl.load_workbook(p)
        lists = [dv.formula1 for dv in wb[T.MASTER].data_validations.dataValidation]
        check("dropdown without the retired statuses", any("REVIEW" in f for f in lists) and not any("CALL READY" in f or "VENDOR CALLED" in f for f in lists), lists)
        labels = [T.text(wb["Dashboard"].cell(r, 1).value) for r in range(1, wb["Dashboard"].max_row + 1)]
        check("Dashboard rows replaced", T.CALLS_LABEL in labels and T.RECRUITER_CALLS_LABEL in labels and "Call Ready" not in labels, labels)
        readme = " ".join(str(c.value) for row in wb["Read Me"].iter_rows() for c in row if c.value)
        check("Read Me updated", "CALL READY" not in readme and "Log a vendor call" in readme)
        rc, o = run(d, "extend-ranges", p)
        check("safe to repeat", "Nothing to change" in o, o)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
