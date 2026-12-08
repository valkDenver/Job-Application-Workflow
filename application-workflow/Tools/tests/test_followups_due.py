"""Tests for follow-ups due (owner's rule, 2026-12-03) and the retired FOLLOW-UP status: a job needs a follow-up today when the latest
email to the recruiter (the first one, or a follow-up recorded as sent) went out between the 2nd working day before today and yesterday,
there is no Reply Date and fewer than 2 follow-ups were sent. Dates are built from today's window, so the tests run on any day.

  python Tools/tests/test_followups_due.py      prints "all tests passed"
"""
import contextlib, datetime as dt, io, os, sys, tempfile
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import openpyxl
import tracker_tool as T
import setup_check as S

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
    run(d, "init", "--name", "Due Test", "--folder", d)
    p = os.path.join(d, "Master Job Tracker - Due_Test.xlsx")
    wb = openpyxl.load_workbook(p)
    ws = wb[T.MASTER]
    head = [c.value for c in ws[1]]
    for i, row in enumerate(rows, 2):
        for k, v in row.items():
            ws.cell(i, head.index(k) + 1).value = v
    wb.save(p)
    return p


def test_the_rule():
    D = dt.date
    check("window on a Wednesday", T.followup_window(D(2026, 12, 2)) == (D(2026, 11, 30), D(2026, 12, 1)))
    check("window on a Monday reaches over the weekend", T.followup_window(D(2026, 12, 7)) == (D(2026, 12, 3), D(2026, 12, 6)))
    check("window after Thanksgiving skips the holidays", T.followup_window(D(2026, 11, 30)) == (D(2026, 11, 24), D(2026, 11, 29)))
    wed = D(2026, 12, 2)
    check("sent Monday: due Wednesday", T.followup_due("EMAIL DRAFTED", D(2026, 11, 30), "", "", wed)[:2] == (True, 1))
    check("sent today: not yet", not T.followup_due("EMAIL DRAFTED", wed, "", "", wed)[0])
    check("sent last Thursday: dropped", not T.followup_due("EMAIL DRAFTED", D(2026, 11, 26), "", "", wed)[0])
    check("replied: never", not T.followup_due("EMAIL DRAFTED", D(2026, 11, 30), "2026-12-01", "", wed)[0])
    check("skipped or closed: never", not T.followup_due("SKIPPED", D(2026, 11, 30), "", "", wed)[0]
          and not T.followup_due("CLOSED", D(2026, 11, 30), "", "", wed)[0])
    one = "2026-12-02: Follow-up sent: #1"
    check("follow-up #1 sent today: not due today, #2 due tomorrow", not T.followup_due("APPLIED", D(2026, 11, 30), "", one, wed)[0]
          and T.followup_due("APPLIED", D(2026, 11, 30), "", one, D(2026, 12, 3))[:2] == (True, 2))
    two = "2026-12-01: Follow-up sent: #1\n\n2026-12-02: Follow-up sent: #2"
    check("after 2 follow-ups: never", not T.followup_due("APPLIED", D(2026, 11, 30), "", two, D(2026, 12, 3))[0])
    check("a follow-up drafted but not sent changes nothing", T.followup_due("APPLIED", D(2026, 11, 30), "", "2026-12-01: Follow-up #1 (no reply)", wed)[0])
    check("no email sent: never", not T.followup_due("EMAIL DRAFTED", None, "", "", wed)[0])


def test_followups_command_and_status_page_count():
    today = dt.date.today()
    first, end = T.followup_window(today)
    iso = lambda d: d.isoformat()
    rows = [
        {"Job ID": "JOB-1001", "Job Title": "Due", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "a@x.com", "Email Sent Date": iso(end)},
        {"Job ID": "JOB-1002", "Job Title": "Sent today", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "b@x.com", "Email Sent Date": iso(today)},
        {"Job ID": "JOB-1003", "Job Title": "Too old", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "c@x.com",
         "Email Sent Date": iso(first - dt.timedelta(days=1))},
        {"Job ID": "JOB-1004", "Job Title": "Replied", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "d@x.com", "Email Sent Date": iso(end),
         "Reply Date": iso(end)},
        {"Job ID": "JOB-1005", "Job Title": "Follow-up 1 sent", "Pipeline Status": "APPLIED", "Recruiter Email": "e@x.com",
         "Email Sent Date": iso(first - dt.timedelta(days=10)), "Notes": f"{iso(first)}: Follow-up sent: #1"},
        {"Job ID": "JOB-1006", "Job Title": "Skipped", "Pipeline Status": "SKIPPED", "Recruiter Email": "f@x.com", "Email Sent Date": iso(end)},
    ]
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, rows)
        rc, o = run(d, "followups", p, "--limit", "0")
        listed = sorted(ln.split("\t")[1] for ln in o.splitlines() if ln.count("\t") > 5 and ln.split("\t")[1].startswith("JOB-"))
        check("followups lists the jobs due today", rc == 0 and listed == ["JOB-1001", "JOB-1005"] and "2 job(s)" in o, o)
        check("the status page counts the same", T.attention_facts(p, today)["followups_due"] == 2, T.attention_facts(p, today))


def test_reply_check_followups_only():
    today = dt.date.today()
    iso = lambda d: d.isoformat()
    rows = [
        {"Job ID": "JOB-1001", "Job Title": "Recent draft", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "a@x.com",
         "Email Sent Date": iso(today - dt.timedelta(days=5)), "Notes": f"{iso(today - dt.timedelta(days=1))}: Follow-up #1 (no reply): Version A, Gmail thread 18aa"},
        {"Job ID": "JOB-1002", "Job Title": "Old draft", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "b@x.com",
         "Email Sent Date": iso(today - dt.timedelta(days=30)), "Notes": f"{iso(today - dt.timedelta(days=20))}: Follow-up #1 (no reply)"},
        {"Job ID": "JOB-1003", "Job Title": "Recorded", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "c@x.com",
         "Email Sent Date": iso(today - dt.timedelta(days=5)),
         "Notes": f"{iso(today - dt.timedelta(days=1))}: Follow-up #1 (no reply)\n\n{iso(today)}: Follow-up sent: #1"},
        {"Job ID": "JOB-1004", "Job Title": "Replied", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "d@x.com",
         "Email Sent Date": iso(today - dt.timedelta(days=5)), "Reply Date": iso(today - dt.timedelta(days=2)),
         "Notes": f"{iso(today - dt.timedelta(days=1))}: Follow-up #1 (answered question)"},
        {"Job ID": "JOB-1005", "Job Title": "No reply, nothing drafted", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "e@x.com",
         "Email Sent Date": iso(today - dt.timedelta(days=3))},
    ]
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, rows)
        rc, o = run(d, "reply-check", p, "--followups-only", "--days", "7", "--limit", "5")
        listed = [ln.split("\t")[1] for ln in o.splitlines() if ln.count("\t") > 4 and ln.split("\t")[1].startswith("JOB-")]
        check("only recent follow-up drafts not recorded as sent, no reply", rc == 0 and listed == ["JOB-1001"] and "18aa" in o, o)
        rc, o = run(d, "reply-check", p)
        check("the plain check still lists sent jobs with no reply", "JOB-1005" in o, o)


def test_follow_up_status_is_retired():
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, [{"Job ID": "JOB-1001", "Job Title": "A", "Pipeline Status": "FOLLOW-UP", "Applied Date": "2026-11-20"},
                        {"Job ID": "JOB-1002", "Job Title": "B", "Pipeline Status": "EMAIL DRAFTED"}])
        wb = openpyxl.load_workbook(p)  # an older tracker: FOLLOW-UP in the dropdown and the Read Me, the old Dashboard row
        for dv in wb[T.MASTER].data_validations.dataValidation:
            if "REVIEW" in (dv.formula1 or ""):
                dv.formula1 = '"REVIEW,SHORTLIST,RESUME NEEDED,RESUME CREATED,EMAIL DRAFTED,APPLIED,FOLLOW-UP,CLOSED,SKIPPED"'
        dash = wb["Dashboard"]
        for r in range(1, dash.max_row + 1):
            if dash.cell(r, 1).value == T.WAITING_LABEL:
                dash.cell(r, 1).value, dash.cell(r, 2).value = "Follow-Up Required", "=0"
        for row in wb["Read Me"].iter_rows():
            for c in row:
                if isinstance(c.value, str) and "> APPLIED > CLOSED" in c.value:
                    c.value = c.value.replace("> APPLIED > CLOSED", "> APPLIED > FOLLOW-UP > CLOSED")
        wb.save(p)
        rc, o = run(d, "set", p, "JOB-1001", "--set", "Pipeline Status=SHORTLIST")
        ws0 = openpyxl.load_workbook(p)[T.MASTER]
        st0 = [c.value for c in ws0[1]].index("Pipeline Status") + 1
        check("set never moves an old FOLLOW-UP row backward", "kept at FOLLOW-UP" in o and ws0.cell(2, st0).value == "FOLLOW-UP", o)
        msg = S.check_tracker(p)
        check("setup says what happens to FOLLOW-UP", "FOLLOW-UP" in msg and "APPLIED" in msg and "extend-ranges" in msg, msg)
        rc, o = run(d, "extend-ranges", p)
        wb = openpyxl.load_workbook(p)
        ws = wb[T.MASTER]
        head = [c.value for c in ws[1]]
        st, nt = head.index("Pipeline Status") + 1, head.index("Notes") + 1
        check("a FOLLOW-UP job becomes APPLIED with a note", ws.cell(2, st).value == "APPLIED" and "FOLLOW-UP retired" in (ws.cell(2, nt).value or "")
              and ws.cell(3, st).value == "EMAIL DRAFTED", (o, ws.cell(2, st).value))
        lists = [dv.formula1 for dv in ws.data_validations.dataValidation]
        check("dropdown without FOLLOW-UP", not any("FOLLOW-UP" in f for f in lists), lists)
        labels = [wb["Dashboard"].cell(r, 1).value for r in range(1, wb["Dashboard"].max_row + 1)]
        check("Dashboard row is Waiting for a reply", T.WAITING_LABEL in labels and "Follow-Up Required" not in labels, labels)
        readme = " ".join(str(c.value) for row in wb["Read Me"].iter_rows() for c in row if c.value)
        check("Read Me without FOLLOW-UP", "FOLLOW-UP" not in readme, readme[:300])
        rc, o = run(d, "extend-ranges", p)
        check("safe to repeat", "Nothing to change" in o, o)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
