"""Tests for Email Sent Date (T14): set --email-sent keeps the first send, edit (the viewer) can fill it, unsent lists the right jobs
per job (not per recruiter), report counts sends, and add-columns adds the column to an older tracker. Offline, temporary folders.

  python Tools/tests/test_email_sent.py      prints "all tests passed"
"""
import contextlib, io, json, os, sys, tempfile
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


def tracker(d, rows, drop_sent_col=False):
    run(d, "init", "--name", "Sent Test", "--folder", d)
    p = os.path.join(d, "Master Job Tracker - Sent_Test.xlsx")
    wb = openpyxl.load_workbook(p)
    ws = wb[T.MASTER]
    head = [c.value for c in ws[1]]
    if drop_sent_col:  # an older tracker without the column
        ws.cell(1, head.index(T.SENT_COL) + 1).value = None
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


ROWS = [  # one recruiter, two jobs: only one of them is sent
    {"Job ID": "JOB-1001", "Job Title": "Okta Engineer", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "r@agency.com",
     "Email Drafted Date": "2026-11-18 (no resume)", "Notes": "2026-11-18, Situation 3, Version A, Gmail thread 18c0aa11bb"},
    {"Job ID": "JOB-1002", "Job Title": "SailPoint Engineer", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "r@agency.com",
     "Email Drafted Date": "2026-11-19 (no resume)", "Notes": "2026-11-19, Situation 3, Version B"},
    {"Job ID": "JOB-1003", "Job Title": "Skipped one", "Pipeline Status": "SKIPPED", "Recruiter Email": "x@y.com", "Email Drafted Date": "2026-11-18"},
    {"Job ID": "JOB-1004", "Job Title": "Not drafted", "Pipeline Status": "REVIEW", "Recruiter Email": "z@y.com"},
]


def test_set_keeps_the_first_send_and_unsent_is_per_job():
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, ROWS)
        rc, o = run(d, "unsent", p)
        check("unsent lists both drafted jobs of the recruiter, not skipped or undrafted ones",
              "2 job(s)" in o and "JOB-1001" in o and "JOB-1002" in o and "JOB-1003" not in o and "JOB-1004" not in o, o)
        check("thread shown when recorded", "18c0aa11bb" in o, o)
        rc, o = run(d, "set", p, "JOB-1001", "--email-sent", "2026-11-19")
        check("send recorded", rc == 0 and value(p, "JOB-1001", T.SENT_COL) == "2026-11-19", o)
        rc, o = run(d, "set", p, "JOB-1001", "--email-sent", "2026-11-21")
        check("first send kept", value(p, "JOB-1001", T.SENT_COL) == "2026-11-19" and "kept at 2026-11-19" in o, o)
        rc, o = run(d, "unsent", p)
        check("the other job of the same recruiter is still unsent", "1 job(s)" in o and "JOB-1002" in o and "JOB-1001" not in o, o)
        rc, o = run(d, "set", p, "JOB-1002", "--email-sent", "19/11/2026")
        check("bad date refused", rc == 2 and "--email-sent needs a date" in o, o)
        rc, o = run(d, "report", p, "--since", "2026-11-15", "--until", "2026-11-21", "--json")
        check("report counts sends", json.loads(o)["emails_sent"] == 1, o)


def test_older_tracker_and_viewer_edit():
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, ROWS, drop_sent_col=True)
        rc, o = run(d, "set", p, "JOB-1002", "--email-sent", "2026-11-20")
        check("column created on first write", rc == 0 and value(p, "JOB-1002", T.SENT_COL) == "2026-11-20", o)
        other = os.path.join(d, "other")
        os.makedirs(other)
        p2 = tracker(other, ROWS, drop_sent_col=True)
        rc, o = run(d, "add-columns", p2)
        check("add-columns adds it", T.SENT_COL in [c.value for c in openpyxl.load_workbook(p2)[T.MASTER][1]], o)
        rc, o = run(d, "edit", p2, "JOB-1001", "--set", f"{T.SENT_COL}=2026-11-18")
        check("the viewer's edit can fill it", rc == 0 and value(p2, "JOB-1001", T.SENT_COL) == "2026-11-18", o)
        rc, o = run(d, "edit", p2, "JOB-1001", "--set", f"{T.SENT_COL}=tomorrow")
        check("edit checks the date", rc == 2, o)


def test_unsent_newest_first_and_days():
    import datetime as dt
    today = dt.date.today()
    day = lambda n: (today - dt.timedelta(days=n)).isoformat()
    rows = [
        {"Job ID": "JOB-1001", "Job Title": "Old", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "a@old.com", "Email Drafted Date": day(40) + " (no resume)"},
        {"Job ID": "JOB-1002", "Job Title": "Mid", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "b@mid.com", "Email Drafted Date": day(5) + " (no resume)"},
        {"Job ID": "JOB-1003", "Job Title": "New", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "c@new.com", "Email Drafted Date": day(1) + " (no resume)"},
        {"Job ID": "JOB-1004", "Job Title": "Mid older", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "b@mid.com", "Email Drafted Date": day(9) + " (no resume)"},
    ]
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, rows)
        rc, o = run(d, "unsent", p, "--limit", "0")
        ids = [ln.split("\t")[1] for ln in o.splitlines() if ln.count("\t") >= 3 and ln.split("\t")[1].startswith("JOB-")]
        check("newest recruiter first, each recruiter's jobs oldest first", ids == ["JOB-1003", "JOB-1004", "JOB-1002", "JOB-1001"], o)
        rc, o = run(d, "unsent", p, "--days", "14", "--limit", "1")
        check("--days drops old drafts; --limit keeps the newest recruiter",
              "3 job(s) with an email drafted in the last 14 days" in o and "JOB-1003" in o and "JOB-1002" not in o and "JOB-1001" not in o, o)
        check("a plain unsent writes no state file", not os.path.exists(os.path.splitext(p)[0] + ".sendcheck.json"))


def test_unsent_rotate_takes_turns():
    import datetime as dt
    today = dt.date.today()
    day = lambda n: (today - dt.timedelta(days=n)).isoformat()
    rows = [{"Job ID": f"JOB-10{i:02d}", "Job Title": f"Role {i}", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": f"r{i}@agency{i}.com",
             "Email Drafted Date": day(i) + " (no resume)"} for i in range(0, 5)]  # JOB-1000 drafted today, the others 1-4 days ago
    listed = lambda o: [ln.split("\t")[1] for ln in o.splitlines() if ln.count("\t") >= 3 and ln.split("\t")[1].startswith("JOB-")]
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, rows)
        state = os.path.splitext(p)[0] + ".sendcheck.json"
        rc, o = run(d, "unsent", p, "--days", "14", "--limit", "2", "--rotate")
        check("rotate: today's draft left out, newest first", listed(o) == ["JOB-1001", "JOB-1002"] and "4 job(s)" in o and "before today" in o, o)
        check("rotate: listed jobs remembered", json.load(open(state, encoding="utf-8"))["checked"] == {"JOB-1001": today.isoformat(), "JOB-1002": today.isoformat()},
              open(state, encoding="utf-8").read())
        rc, o = run(d, "unsent", p, "--days", "14", "--limit", "2", "--rotate")
        check("rotate: the next run takes the next recruiters", listed(o) == ["JOB-1003", "JOB-1004"], o)
        rc, o = run(d, "unsent", p, "--days", "14", "--limit", "2", "--rotate")
        check("rotate: all checked today, starts again from the newest", listed(o) == ["JOB-1001", "JOB-1002"], o)
        run(d, "set", p, "JOB-1001", "--email-sent", day(1))
        rc, o = run(d, "unsent", p, "--days", "14", "--limit", "0", "--rotate")
        check("rotate: a sent job drops out of the list and the state file", "JOB-1001" not in listed(o)
              and "JOB-1001" not in json.load(open(state, encoding="utf-8"))["checked"], o)
        with open(state, "w", encoding="utf-8") as f:
            f.write("not json")
        rc, o = run(d, "unsent", p, "--days", "14", "--limit", "1", "--rotate")
        check("rotate: a damaged state file is ignored", rc == 0 and len(listed(o)) == 1, o)
        rc, o = run(d, "unsent", p)
        check("rotate never touches the tracker (4 unsent: only JOB-1001 was marked sent)", "4 job(s)" in o and "JOB-1000" in o, o)


def test_reply_date_followups_sent_and_reply_check():
    import datetime as dt
    today = dt.date.today()
    recent, old = (today - dt.timedelta(days=3)).isoformat(), (today - dt.timedelta(days=60)).isoformat()
    rows = [
        {"Job ID": "JOB-1001", "Job Title": "Okta Engineer", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "r@agency.com",
         "Email Drafted Date": recent + " (no resume)", "Email Sent Date": recent,
         "Notes": f"{recent}, Situation 3, Gmail thread 18c0aa11bb\n\n{recent}: Follow-up #1 (no reply): Version A, Gmail thread 18c0aa22cc"},
        {"Job ID": "JOB-1002", "Job Title": "Old sent", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "q@agency.com",
         "Email Drafted Date": old + " (no resume)", "Email Sent Date": old},  # sent too long ago and no follow-up: not listed
        {"Job ID": "JOB-1003", "Job Title": "Old with follow-up", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "q@agency.com",
         "Email Drafted Date": old + " (no resume)", "Email Sent Date": old, "Notes": f"{old}: Follow-up #1 (no reply)"},
        {"Job ID": "JOB-1004", "Job Title": "Not sent", "Pipeline Status": "EMAIL DRAFTED", "Recruiter Email": "z@y.com",
         "Email Drafted Date": recent + " (no resume)"},
        {"Job ID": "JOB-1005", "Job Title": "Skipped", "Pipeline Status": "SKIPPED", "Recruiter Email": "s@y.com", "Email Sent Date": recent},
    ]
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, rows)
        rc, o = run(d, "reply-check", p)
        check("reply-check: recent sent with no reply, and old sent with a follow-up not recorded",
              rc == 0 and "2 sent job(s)" in o and "JOB-1001" in o and "JOB-1003" in o and not any(j in o for j in ("JOB-1002", "JOB-1004", "JOB-1005")), o)
        check("reply-check shows the follow-up numbers and the latest thread", "#1" in o and "18c0aa22cc" in o, o)
        rc, o = run(d, "set", p, "JOB-1001", "--replied", recent)
        check("reply recorded, column created", rc == 0 and value(p, "JOB-1001", T.REPLY_COL) == recent, o)
        rc, o = run(d, "set", p, "JOB-1001", "--replied", today.isoformat())
        check("first reply kept", value(p, "JOB-1001", T.REPLY_COL) == recent and "kept at" in o, o)
        rc, o = run(d, "set", p, "JOB-1001", "--followup-sent", f"1={recent}")
        notes = value(p, "JOB-1001", "Notes")
        check("follow-up send noted", rc == 0 and f"{recent}: Follow-up sent: #1" in notes, notes)
        rc, o = run(d, "set", p, "JOB-1001", "--followup-sent", f"1={today.isoformat()}")
        check("a follow-up number is recorded once", value(p, "JOB-1001", "Notes").count("Follow-up sent: #1") == 1 and "already recorded" in o, o)
        rc, o = run(d, "set", p, "JOB-1003", "--followup-sent", "one=2026-11-20")
        check("bad --followup-sent refused", rc == 2 and "N=YYYY-MM-DD" in o, o)
        rc, o = run(d, "set", p, "JOB-1003", "--replied", "20/11/2026")
        check("bad --replied refused", rc == 2 and "--replied needs a date" in o, o)
        rc, o = run(d, "reply-check", p)
        check("replied with every follow-up recorded: no longer listed", "JOB-1001" not in o and "JOB-1003" in o, o)
        rc, o = run(d, "report", p, "--since", recent, "--until", recent, "--json")
        check("a follow-up send is not counted as a follow-up drafted", json.loads(o)["followups"] == 1, o)
        facts = T.attention_facts(p, today)
        check("a follow-up send counts as activity", facts["last_active"] is not None, facts)
        other = os.path.join(d, "other")
        os.makedirs(other)
        p2 = tracker(other, rows)
        rc, o = run(d, "add-columns", p2)
        check("add-columns adds Reply Date", T.REPLY_COL in [c.value for c in openpyxl.load_workbook(p2)[T.MASTER][1]], o)
        older = os.path.join(d, "older")
        os.makedirs(older)
        p3 = tracker(older, [{"Job ID": "JOB-1001", "Pipeline Status": "REVIEW"}], drop_sent_col=True)
        rc, o = run(d, "reply-check", p3)
        check("no Email Sent Date column: nothing to check", rc == 0 and "no \"Email Sent Date\" column" in o, o)


def test_edit_fills_applied_date_and_follow_up_is_retired():
    import datetime as dt
    today = dt.date.today().isoformat()
    rows = [{"Job ID": "JOB-1001", "Job Title": "A", "Pipeline Status": "EMAIL DRAFTED"},
            {"Job ID": "JOB-1002", "Job Title": "B", "Pipeline Status": "EMAIL DRAFTED"},
            {"Job ID": "JOB-1003", "Job Title": "C", "Pipeline Status": "APPLIED"},  # applied before, never dated
            {"Job ID": "JOB-1004", "Job Title": "D", "Pipeline Status": "EMAIL DRAFTED", "Applied Date": "2026-11-20"}]
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, rows)
        run(d, "edit", p, "JOB-1001", "--set", "Pipeline Status=APPLIED")
        check("APPLIED fills today", value(p, "JOB-1001", "Applied Date") == today, value(p, "JOB-1001", "Applied Date"))
        rc, o = run(d, "edit", p, "JOB-1002", "--set", "Pipeline Status=FOLLOW-UP")
        check("FOLLOW-UP is no longer a status", rc == 2 and "not a Pipeline Status" in o and value(p, "JOB-1002", "Pipeline Status") == "EMAIL DRAFTED", o)
        run(d, "edit", p, "JOB-1004", "--set", "Pipeline Status=APPLIED")
        check("an Applied Date already there is kept", str(value(p, "JOB-1004", "Applied Date"))[:10] == "2026-11-20", value(p, "JOB-1004", "Applied Date"))


def test_set_never_marks_applied_and_drafts_need_a_gmail_thread():
    rows = [{"Job ID": "JOB-1001", "Job Title": "A", "Pipeline Status": "RESUME CREATED", "Resume Filename": "a.docx"},
            {"Job ID": "JOB-1002", "Job Title": "B", "Pipeline Status": "REVIEW"}]
    with tempfile.TemporaryDirectory() as d:
        p = tracker(d, rows)
        for st in ("APPLIED", "applied"):
            rc, o = run(d, "set", p, "JOB-1001", "--set", f"Pipeline Status={st}")
            check(f"set refuses {st}", rc == 2 and "Only the candidate marks" in o and value(p, "JOB-1001", "Pipeline Status") == "RESUME CREATED", o)
        rc, o = run(d, "set", p, "JOB-1001", "--set", "Pipeline Status=FOLLOW-UP")
        check("set refuses the retired FOLLOW-UP", rc == 2 and "not a Pipeline Status" in o, o)
        rc, o = run(d, "set", p, "JOB-1001", "--set", "Pipeline Status=EMAIL DRAFTED", "--email-drafted", "none", "--note", "Situation 3")
        check("EMAIL DRAFTED without a Gmail thread is refused", rc == 2 and "Gmail thread" in o and value(p, "JOB-1001", T.EMAIL_COL) is None, o)
        rc, o = run(d, "set", p, "JOB-1001", "--email-drafted", "none", "--note", "Follow-up #1")
        check("--email-drafted alone also needs the thread", rc == 2 and value(p, "JOB-1001", T.EMAIL_COL) is None, o)
        rc, o = run(d, "set", p, "JOB-1001", "--set", "Pipeline Status=EMAIL DRAFTED", "--email-drafted", "none",
                    "--note", "Situation 3, Version A, Gmail thread 18c0aa11bb")
        notes = value(p, "JOB-1001", "Notes") or ""
        check("Module 04's draft is recorded, with a status note", rc == 0 and value(p, "JOB-1001", "Pipeline Status") == "EMAIL DRAFTED"
              and "Pipeline Status set to EMAIL DRAFTED by Claude (tracker_tool set) (was RESUME CREATED)" in notes, (o, notes))
        rc, o = run(d, "set", p, "JOB-1002", "--set", "Pipeline Status=RESUME NEEDED")
        check("every status change writes a note", "Pipeline Status set to RESUME NEEDED by Claude" in (value(p, "JOB-1002", "Notes") or ""), o)
        rc, o = run(d, "set", p, "JOB-1002", "--note", "just a note")
        check("no note about a status that did not change", (value(p, "JOB-1002", "Notes") or "").count("Pipeline Status set to") == 1, o)
        rc, o = run(d, "edit", p, "JOB-1002", "--set", "Pipeline Status=APPLIED")
        check("the viewer (edit) still marks APPLIED", rc == 0 and value(p, "JOB-1002", "Pipeline Status") == "APPLIED", o)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
