# Tracker contract

The rules every writer of a candidate's Master Job Tracker follows. Today there are two writers: `Tools/tracker_tool.py` (Claude's
modules, the tracker viewer through `Tools/tracker_server.py`) and Dice auto-apply's `dice-auto-apply/Tools/tracker_io.py`. Any new
writer, including a database-backed one, must follow the same rules.

Every rule here was read from the code, not from memory. The tests that hold the writers to it:

| Test | Pins |
| --- | --- |
| `Tools/tests/test_golden.py` | All 24 `tracker_tool` commands, their output text and every cell they change, plus the refusals below |
| `dice-auto-apply/Tools/tests/test_golden_io.py` | Dice's writes, and that its copy of the rules still matches `tracker_tool` |
| `dice-auto-apply/Tools/tests/test_contract.py` | Dice's columns and statuses against the template |
| `Tools/tests/test_store.py` | The storage layer's reads and writes, on every implementation |

Both writers read and write through one storage layer, `Tools/tracker_store.py` (migration Phase 1): the rules below stay in the
writers; the storage layer knows only sheets, rows, cells and Notes. A candidate's tracker is in the database (on their portal; their
computer's tools refuse without a portal connection); the workbook is the import and export format, and what the tests and the
owner's tools work on. Excel-only behaviour (the lock file, the in-place save, the file-time check, dropdowns, formulas, the
Dashboard) lives in its Excel implementation.

A change to a rule changes this file, the code and the expected results of those tests in the same pull request.

## 1. Columns

The Master Tracker's columns, in the template's order: Job ID, Priority, Source Portal, Run Timestamp, Job Title, Company,
Staffing Company, Location / Work Arrangement, Hourly Rate, Rate Verified?, C2C Status, Posted / Posting Age, Job URL, Recruiter
Name, Recruiter Email, Red Flags, Pipeline Status, Vendor Call Date, Resume Filename, Resume Path, Applied Date, Follow-Up Date,
Notes, Applicants, Recruiter Phone, Date Found, Seniority, Verification Notes, Why Niche / Potentially Niche, Skip Reason, Tier
Reason, Email Drafted Date, Email Sent Date, Submitted Date, Reply Date.

- Columns are found by name, never by position. `add-columns` adds a missing column (for example **Resume Created Date**) at the end;
  `import-feed` adds a feed column the tracker lacks at the end.
- Job IDs are `JOB-####`.
- The JD Store holds Job ID, Job Title and Full Job Description; Excluded Jobs holds the jobs a run excluded.

## 2. Pipeline Status

| Status | Rank |
| --- | --- |
| FOUND, REVIEW | 0 |
| SELECTED, SHORTLIST | 1 |
| RESUME NEEDED | 4 |
| RESUME CREATED | 5 |
| EMAIL DRAFTED | 6 |
| APPLIED | 7 |
| CLOSED | 9 |
| SKIPPED | outside the ranking |

Retired statuses, moved by `extend-ranges` with a dated note: CALL READY and VENDOR CALLED to REVIEW (vendor calls are events now),
FOLLOW-UP to APPLIED (follow-ups are tracked in Notes). Until moved, a retired status ranks as the status it moves to.

## 3. Who may change the status

| Rule | Where |
| --- | --- |
| A status never moves backward through `set`; the request is kept as a report line, not an error | `tracker_tool set` |
| APPLIED is set only by the candidate (the viewer, through `edit`) or by Dice auto-apply; `set` refuses it | `CANDIDATE_ONLY_STATUSES` |
| Through `set`, EMAIL DRAFTED and the Email Drafted Date are recorded only for a Gmail draft Module 04 created: `--note` must name its `Gmail thread <id>`. The candidate's `edit` may set them without one | `tracker_tool set` |
| A SKIPPED or CLOSED job is changed by `set` only with `--confirmed-closed`, and SKIPPED is kept even then; only `reopen` reopens it | `tracker_tool set`, `reopen` |
| `skip` needs `--force` for an APPLIED job (or one in the retired FOLLOW-UP). `set --set "Pipeline Status=SKIPPED"` has no such check and writes no Skip Reason (section 8) | `tracker_tool skip`, `set` |
| `reopen` works only on a SKIPPED job | `tracker_tool reopen` |
| Every status change through `set`, `edit`, `skip` and `reopen` leaves a dated Notes line naming who made it; Dice writes one only when the queued item carries a note (section 8) | all writers |
| Dice sets APPLIED unless the status is already APPLIED, CLOSED or SKIPPED (or the retired FOLLOW-UP); those are kept and reported | `tracker_io` |

## 4. Fields

- **`set` may write:** Pipeline Status, Resume Filename, Resume Path, Follow-Up Date (`SETTABLE`), plus Notes and the email, reply,
  follow-up and submission flags.
- **`edit` may write** (the viewer's edits): Pipeline Status, Resume Filename, Resume Path, Resume Created Date, Applied Date,
  Follow-Up Date, Email Drafted Date, Email Sent Date, Submitted Date, Recruiter Name, Recruiter Email, Recruiter Phone
  (`USER_FIELDS`). Any other column is refused.
- **Dates:** `edit` refuses a date that is not ISO (`YYYY-MM-DD`; Python also accepts forms like `20261118`) in Applied, Follow-Up,
  Email Sent, Submitted and Resume Created Date. `set` checks the dates of `--email-sent`, `--submitted`, `--replied` and
  `--followup-sent`, but writes `--set "Follow-Up Date=..."` unchecked.
- **First value kept:** `set` keeps the first Email Sent, Submitted and Reply Date recorded and reports the later one. `edit` (the
  candidate's correction) overwrites Email Sent and Submitted Date.
- **Recruiter Email** must be one plain address; the tool refuses text around it.
- **Resume Path:** `set` takes an http(s) link as it is, or an absolute local path: an existing folder that holds the Resume
  Filename, or a full file path with that name (its folder is stored). `edit` keeps only the folder of a pasted file path and does not
  check that the folder exists. Dice writes the path it was given unchecked (section 8). The local checks read the candidate's own
  disk, so any writer that is not on that computer must run them there first: a server that runs `tracker_tool` on a database
  tracker sets `SERVER_MODE` (no step reads its own disk; `init` and `import-feed` are refused: there new jobs come only from feeds
  the owner records, never from a workbook a candidate sends), and the candidate's computer runs
  `tracker_tool.local_checks` on the arguments before sending them (the same checks and refusals as `set` and `edit` today).
- **Resume Created Date** is filled the first time a job's Resume Path is set.
- **Dice** writes Applied Date, Resume Path and Resume Filename only when the cell is empty.

## 5. Notes

- One line per event: `YYYY-MM-DD: <text>`, separated by a blank line, appended at the end.
- Calls: `YYYY-MM-DD: Vendor call (recruiter called|I called): <what was discussed>`. A call never changes the status; Vendor Call
  Date keeps the earliest call's day (it moves back when an older call is logged); the same call is not logged twice.
- Follow-ups: drafted `YYYY-MM-DD: Follow-up #N (<reason>): Version X` (Module 04's draft), sent
  `YYYY-MM-DD: Follow-up sent: #N`. `reply-check` and `followups` read both; the "Follow-ups so far" column of `followups` counts
  drafted ones.
- Email tags: `Situation 1` to `4`, `Version A` to `C`; drafts name their `Gmail thread <id>`.
- Dice never writes the same line twice (a retried flush).

## 6. Follow-ups

A job is due a follow-up when its latest email (the Email Sent Date or the latest `Follow-up sent` line) went out in the last two
working days before today, it has no Reply Date, it is not SKIPPED or CLOSED, and fewer than 2 follow-ups were sent. Working days
skip weekends, US federal holidays (observed dates) and the Friday after Thanksgiving. Each follow-up number is recorded once.

## 7. Saving safely

- A workbook open in Excel is refused (the workbook implementation: tests and owner tools); nothing is written. On Windows that means a `~$` lock file and the workbook locked (a lock
  file left by a crash is ignored); on other systems the lock file alone is refused.
- `edit --if-unchanged-since <time>` refuses when the file changed after the viewer read it. On the database: when that job changed
  after the time, exactly, up to the moment the edit is saved (a change landing in between makes the save refuse).
- Dice loads, applies its queue and checks the file's time before saving; if someone saved in between, it starts again.
- Saves rewrite the existing file in place, so Google Drive keeps one file with versions.

A database-backed writer replaces the file checks with a version number per job: a change based on an older version is refused
with the current state.

## 8. Differences between the two writers today

Found while writing the golden tests. Left as they are in this phase; each is a decision for later:

1. Dice still treats the retired FOLLOW-UP as a final status; `tracker_tool` retires it.
2. When the candidate already set SKIPPED or CLOSED, Dice keeps the status but still writes the Applied Date and its note, so a
   skipped job can carry an Applied Date.
3. A Dice flush whose only queued item names an unknown job still saves the workbook once.
4. Dice writes Resume Path and Resume Filename without the checks `set` makes (the folder exists and holds the file).
5. Dice sets APPLIED without a Notes line when the queued item has no note.
6. `set --set "Pipeline Status=SKIPPED"` skips an APPLIED job without `--force` and writes no Skip Reason, unlike `skip` (pinned by
   the golden case "set SKIPPED on an applied job").
