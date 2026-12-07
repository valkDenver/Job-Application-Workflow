"""Golden tests for tracker_tool.py (migration Phase 0, P0.1): every one of its 24 commands, and the refusals that pin its rules, run on
the synthetic fixture tracker in golden/fixtures.py with "today" fixed. For each case the exit code, the printed output and every
cell the command changed are compared with golden/expected.json. A difference means the tool now behaves differently: either a bug,
or an intended change whose new expected results the owner reviews before they are recorded.

  python Tools/tests/test_golden.py            prints "all tests passed", or each difference
  python Tools/tests/test_golden.py --update   records the current results as expected (review the diff of expected.json before committing)

Every case runs on each storage implementation (tracker_store.py, migration Phase 1): the workbook, and the database when
TRACKER_TEST_DATABASE_URL names a local Postgres test database (golden/db_backend.py; skipped otherwise, and the result line says so).
Both must give the expected output and the expected changes to the Master Tracker, JD Store and Excluded Jobs; the expected results are
recorded from the workbook only. The database copy of the fixture must also read back exactly like the workbook before each case.

Offline; temporary folders only; never touches a real tracker, tracker_path.txt or feed. What it does not compare: cell formatting,
dropdowns and formulas (extend-ranges and add-columns change those; their printed output and cell values are compared).
"""
import datetime as _real, json, os, re, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
GOLDEN = os.path.join(HERE, "golden")
sys.path.insert(0, TOOLS)
sys.path.insert(0, GOLDEN)
import openpyxl
import tracker_tool as T
import fixtures as F
import db_backend as DB

EXPECTED = os.path.join(GOLDEN, "expected.json")
COMMANDS = ["get", "related", "followups", "next-id", "drafted-notes", "last-run", "summary", "unsent", "reply-check", "call", "report",
            "list", "check-contacts", "recheck-list", "set", "prune-excluded", "skipped", "add-columns", "skip", "reopen", "edit",
            "extend-ranges", "init", "import-feed"]

# (case name, command arguments; "{T}" is the fixture tracker, "{F}" the feed file, "{D}" the temporary folder).
# A case named "...refused..." must exit with code 2.
CASES = [
    # read commands
    ("get a job", ["get", "{T}", "JOB-1003"]),
    ("get refused: job not in the tracker", ["get", "{T}", "JOB-9999"]),
    ("related jobs of the same staffing company", ["related", "{T}", "JOB-1012"]),
    ("followups due today", ["followups", "{T}"]),
    ("followups for named jobs", ["followups", "{T}", "--jobs", "JOB-1004,JOB-1007,JOB-9999"]),
    ("followups on a day", ["followups", "{T}", "--on", F.day(-3)]),
    ("followups refused: bad day", ["followups", "{T}", "--on", "yesterday"]),
    ("next-id", ["next-id", "{T}"]),
    ("drafted-notes", ["drafted-notes", "{T}"]),
    ("drafted-notes excluding one job", ["drafted-notes", "{T}", "--exclude", "JOB-1004"]),
    ("last-run", ["last-run", "{T}"]),
    ("summary", ["summary", "{T}"]),
    ("unsent drafts", ["unsent", "{T}"]),
    ("unsent with days, limit and rotate", ["unsent", "{T}", "--days", "14", "--limit", "5", "--rotate"]),
    ("reply-check", ["reply-check", "{T}"]),
    ("reply-check follow-ups only", ["reply-check", "{T}", "--followups-only", "--days", "7", "--limit", "5"]),
    ("report for a period as JSON", ["report", "{T}", "--since", F.day(-9), "--until", F.day(0), "--json"]),
    ("report for the default 7 days", ["report", "{T}"]),
    ("list RESUME NEEDED", ["list", "{T}"]),
    ("list by status and jobs", ["list", "{T}", "--status", "REVIEW", "--jobs", "JOB-1001,JOB-1009,JOB-1012"]),
    ("recheck-list", ["recheck-list", "{T}"]),
    ("check-contacts", ["check-contacts", "{T}"]),
    ("skipped", ["skipped", "{T}"]),
    ("skipped all", ["skipped", "{T}", "--all"]),
    ("skipped with a limit", ["skipped", "{T}", "--limit", "1"]),
    ("skipped all ignores the limit", ["skipped", "{T}", "--limit", "1", "--all"]),
    # set
    ("set resume fields and status", ["set", "{T}", "JOB-1002", "--set", "Pipeline Status=RESUME CREATED",
                                      "--set", "Resume Filename=Golden_Cloud_Engineer_1002.docx", "--set", "Resume Path={RESUME_DIR}"]),
    ("set refused: resume folder missing", ["set", "{T}", "JOB-1002", "--set", "Resume Path={D}/no such folder"]),
    ("set refused: resume file not in the folder", ["set", "{T}", "JOB-1002", "--set", "Resume Filename=Not_There.docx",
                                                    "--set", "Resume Path={RESUME_DIR}"]),
    ("set refused: APPLIED is candidate-only", ["set", "{T}", "JOB-1003", "--set", "Pipeline Status=APPLIED"]),
    ("set a status backwards", ["set", "{T}", "JOB-1004", "--set", "Pipeline Status=REVIEW"]),
    ("set refused: email drafted without a Gmail thread", ["set", "{T}", "JOB-1003", "--set", "Pipeline Status=EMAIL DRAFTED", "--email-drafted", "attached"]),
    ("set email drafted with resume", ["set", "{T}", "JOB-1003", "--set", "Pipeline Status=EMAIL DRAFTED", "--email-drafted", "attached",
                                       "--note", "Situation 4, Version A. Gmail thread golden1003"]),
    ("set email sent", ["set", "{T}", "JOB-1004", "--email-sent", F.day(-1)]),
    ("set refused: email sent is not a date", ["set", "{T}", "JOB-1004", "--email-sent", "monday"]),
    ("set replied", ["set", "{T}", "JOB-1005", "--replied", F.day(0)]),
    ("set follow-up sent", ["set", "{T}", "JOB-1011", "--followup-sent", "2=" + F.day(0)]),
    ("set submitted", ["set", "{T}", "JOB-1006", "--submitted", F.day(-1)]),
    ("set a note", ["set", "{T}", "JOB-1001", "--note", "Recruiter asked for a call on Friday"]),
    ("set SKIPPED on an applied job", ["set", "{T}", "JOB-1006", "--set", "Pipeline Status=SKIPPED"]),
    ("set refused: skipped job needs confirmation", ["set", "{T}", "JOB-1007", "--set", "Pipeline Status=RESUME NEEDED"]),
    ("set on a skipped job, confirmed", ["set", "{T}", "JOB-1007", "--set", "Pipeline Status=RESUME NEEDED", "--confirmed-closed"]),
    # call
    ("call logged as an event", ["call", "{T}", "JOB-1006", "--by", "recruiter", "--date", F.day(-1), "--note", "Rate 70 C2C, interview next week"]),
    ("call refused: who called is missing", ["call", "{T}", "JOB-1006", "--note", "Rate 70 C2C, interview next week"]),
    ("call refused: in the future", ["call", "{T}", "JOB-1006", "--by", "me", "--date", F.day(1), "--note", "Rate 70 C2C, interview next week"]),
    # prune-excluded
    ("prune-excluded", ["prune-excluded", "{T}"]),
    # edit
    ("edit recruiter email", ["edit", "{T}", "JOB-1009", "--set", "Recruiter Email=bob@example.com"]),
    ("edit refused: not an email", ["edit", "{T}", "JOB-1009", "--set", "Recruiter Email=bob at example dot com"]),
    ("edit refused: field not editable", ["edit", "{T}", "JOB-1001", "--set", "Job Title=Something else"]),
    ("edit refused: bad date", ["edit", "{T}", "JOB-1006", "--set", "Applied Date=last week"]),
    ("edit refused: saved by someone else", ["edit", "{T}", "JOB-1001", "--set", "Follow-Up Date=" + F.day(2), "--if-unchanged-since", "1"]),
    ("edit applied date", ["edit", "{T}", "JOB-1005", "--set", "Applied Date=" + F.day(0), "--set", "Pipeline Status=APPLIED"]),
    # skip and reopen
    ("skip a job", ["skip", "{T}", "JOB-1001", "--reason", "Rate too low"]),
    ("skip refused: applied job needs force", ["skip", "{T}", "JOB-1006", "--reason", "Client changed"]),
    ("skip an applied job with force", ["skip", "{T}", "JOB-1006", "--reason", "Client changed", "--force"]),
    ("reopen a skipped job", ["reopen", "{T}", "JOB-1007"]),
    ("reopen refused: job is not skipped", ["reopen", "{T}", "JOB-1001"]),
    # tracker upkeep
    ("add-columns", ["add-columns", "{T}"]),
    ("extend-ranges", ["extend-ranges", "{T}"]),
    ("extend-ranges moves retired statuses", ["extend-ranges", "{T}"]),
    ("extend-ranges on an older tracker", ["extend-ranges", "{T}"]),
    # import-feed
    ("import-feed refused: first run without a start", ["import-feed", "{T}", "--feed", "{F}"]),
    ("import-feed first run from a start", ["import-feed", "{T}", "--feed", "{F}", "--after", "JOB-1012"]),
    ("import-feed dry run", ["import-feed", "{T}", "--feed", "{F}", "--dry-run"]),
    ("import-feed new jobs only", ["import-feed", "{T}", "--feed", "{F}"]),
    # init (runs in an empty folder)
    ("init a new tracker", ["init", "--name", "Golden Two", "--folder", "{D}"]),
]
INIT_CASES = {"init a new tracker"}
EMPTY_TRACKER_CASES = {"import-feed refused: first run without a start", "import-feed first run from a start"}  # a tracker with no jobs yet
RETIRED_CASES = {"extend-ranges moves retired statuses"}  # the fixture plus rows in retired statuses
MORE_CASES = {"skipped with a limit", "skipped all ignores the limit", "reply-check follow-ups only"}  # the fixture plus the MORE rows
SHORT_RANGE_CASES = {"extend-ranges on an older tracker"}  # filter and dropdowns end at row 1000
# Cases only a workbook has, and why. Every other case runs on the database too.
EXCEL_ONLY = {"init a new tracker": "init makes a new workbook from the template; a database tracker is made by import (tracker_store_db)",
              "extend-ranges on an older tracker": "it changes only a workbook's filter and dropdown ranges, which the database has none of"}


def norm_out(text, d):
    """Printed output with the temporary folder, Windows separators and run-specific temp file names made stable."""
    for p in (d, os.path.realpath(d)):
        text = text.replace(p, "<DIR>").replace(p.replace("\\", "/"), "<DIR>")
    text = text.replace("\\", "/")
    text = re.sub(r"trk_[A-Za-z0-9_]+\.xlsx", "trk_<TMP>.xlsx", text)
    return text.splitlines()


def cell_text(v, d):
    if isinstance(v, (_real.datetime, _real.date)):
        return v.isoformat()
    if isinstance(v, str):
        for p in (d, os.path.realpath(d)):
            if p in v or p.replace("\\", "/") in v:  # a path inside the temporary folder (Resume Path): stable across runs
                return v.replace(p, "<DIR>").replace(p.replace("\\", "/"), "<DIR>").replace("\\", "/")
    return v


def snapshot(path, d):
    """{"Sheet!row:Header": value} for every non-empty cell of every sheet (headers taken from row 1)."""
    snap = {}
    if not os.path.exists(path):
        return snap
    wb = openpyxl.load_workbook(path)
    for ws in wb.worksheets:
        head = [c.value for c in ws[1]] if ws.max_row else []
        for row in ws.iter_rows():
            for c in row:
                if c.value is None:
                    continue
                h = head[c.column - 1] if c.column - 1 < len(head) and head[c.column - 1] else f"col{c.column}"
                snap[f"{ws.title}!{c.row}:{h}"] = cell_text(c.value, d)
        if ws.auto_filter.ref:  # row 0: the sheet's filter and dropdown ranges (extend-ranges changes them)
            snap[f"{ws.title}!0:filter"] = str(ws.auto_filter.ref)
        dropdowns = sorted(str(dv.sqref) for dv in ws.data_validations.dataValidation)
        if dropdowns:
            snap[f"{ws.title}!0:dropdowns"] = dropdowns
    wb.close()
    return snap


def changes(before, after):
    keys = sorted(set(before) | set(after), key=lambda k: (k.split("!")[0], int(k.split("!")[1].split(":")[0]), k))
    return {k: [before.get(k), after.get(k)] for k in keys if before.get(k) != after.get(k)}


def data_sheets(snap):
    """The cells of the sheets the database also has (row 0, a workbook's filter and dropdown ranges, left out)."""
    return {k: v for k, v in snap.items() if k.split("!")[0] in DB.DATA_SHEETS and not k.split("!")[1].startswith("0:")}


def run_case(name, args, backend="excel"):
    real_dt = T.dt
    T.dt = F.fixed_datetime_module()
    try:
        with tempfile.TemporaryDirectory() as d:
            if name in INIT_CASES:
                tracker, feed = None, None
            else:
                tracker = F.build_tracker(T, d, empty=name in EMPTY_TRACKER_CASES, retired=name in RETIRED_CASES,
                                         more=name in MORE_CASES, short_ranges=name in SHORT_RANGE_CASES)
                feed = F.build_feed(T, d)
            target = tracker
            if backend == "db":  # the same fixture, copied into the database; it must read back exactly like the workbook
                workbook = data_sheets(snapshot(tracker, d))
                target = DB.load(tracker)
                before = DB.snapshot(target, cell_text, d)
                if before != workbook:
                    return {"import": "the database copy of the fixture differs from the workbook: " + str(changes(workbook, before))[:600]}
            argv = [a.replace("{T}", target or "").replace("{F}", feed or "").replace("{RESUME_DIR}", os.path.join(d, F.RESUME_DIR))
                    .replace("{D}", d) for a in args]
            if backend == "db":
                rc, out = F.run(T, d, *argv)
                return {"rc": rc, "out": norm_out(out, d), "changes": changes(before, DB.snapshot(target, cell_text, d))}
            before = snapshot(tracker, d) if tracker else {}
            rc, out = F.run(T, d, *argv)
            if name in INIT_CASES:
                made = os.path.join(d, f"Master Job Tracker - {T.file_safe_name('Golden Two')}.xlsx")
                wb = openpyxl.load_workbook(made)
                result = {"rc": rc, "out": norm_out(out, d), "sheets": wb.sheetnames,
                          "header": [c.value for c in wb[T.MASTER][1] if c.value], "rows": wb[T.MASTER].max_row}
                wb.close()
                return result
            return {"rc": rc, "out": norm_out(out, d), "changes": changes(before, snapshot(tracker, d))}
    finally:
        T.dt = real_dt


def main(argv):
    update = "--update" in argv
    results = {name: run_case(name, args) for name, args in CASES}
    problems = []
    covered = {args[0] for _, args in CASES}
    missing = [c for c in COMMANDS if c not in covered]
    if missing:
        problems.append("commands with no case: " + ", ".join(missing))
    for name, args in CASES:
        r = results[name]
        if "refused" in name and r["rc"] != 2:
            problems.append(f"{name}: expected a refusal (exit 2), got {r['rc']}: {r['out'][:3]}")
        if "refused" not in name and r["rc"] != 0:
            problems.append(f"{name}: expected success (exit 0), got {r['rc']}: {r['out'][:3]}")
    if update:
        with open(EXPECTED, "w", encoding="utf-8", newline="\n") as f:
            json.dump(results, f, indent=1, ensure_ascii=False, sort_keys=True)
            f.write("\n")
        print(f"recorded {len(results)} cases in {os.path.relpath(EXPECTED, TOOLS)}; review its diff before committing")
    else:
        if not os.path.exists(EXPECTED):
            problems.append("no expected results yet: run with --update and review them")
        else:
            with open(EXPECTED, encoding="utf-8") as f:
                expected = json.load(f)
            for name in sorted(set(expected) | set(results)):
                if name not in results:
                    problems.append(f"{name}: in expected.json but no longer a case")
                elif name not in expected:
                    problems.append(f"{name}: new case with no expected result (run --update and review)")
                elif json.loads(json.dumps(results[name])) != expected[name]:
                    e, g = expected[name], json.loads(json.dumps(results[name]))
                    diff = [f"{k}: expected {e.get(k)!r} got {g.get(k)!r}" for k in sorted(set(e) | set(g)) if e.get(k) != g.get(k)]
                    problems.append(f"{name}: differs\n    " + "\n    ".join(d[:800] for d in diff))
    skipped = DB.why_not()
    if not update and not skipped and os.path.exists(EXPECTED):  # the database: the same cases, the same expected results
        with open(EXPECTED, encoding="utf-8") as f:
            expected = json.load(f)
        for name, args in CASES:
            if name in EXCEL_ONLY:
                continue
            got = json.loads(json.dumps(run_case(name, args, "db")))
            e = dict(expected[name], changes=data_sheets(expected[name]["changes"]))
            if got != e:
                diff = [f"{k}: expected {e.get(k)!r} got {got.get(k)!r}" for k in sorted(set(e) | set(got)) if e.get(k) != got.get(k)]
                problems.append(f"{name} (database): differs\n    " + "\n    ".join(x[:800] for x in diff))
            elif any(k.split("!")[0] not in DB.DATA_SHEETS for k in expected[name]["changes"]):
                # a workbook's filter and dropdown ranges (row 0) may change with a column; another sheet changing means the database misses it
                problems.append(f"{name} (database): the workbook also changes sheets the database does not have")
    if problems:
        print("FAILED:\n  " + "\n  ".join(problems))
        return 1
    if not update:
        where = "workbook" + (f"; database skipped: {skipped}" if skipped else
                              f" and database ({len(CASES) - len(EXCEL_ONLY)} cases; Excel only: {', '.join(EXCEL_ONLY)})")
        print(f"all tests passed ({where})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
