"""Synthetic fixtures for the golden tests (test_golden.py): one tracker with a row in every status and every kind of date, Notes in
today's formats, broken recruiter contacts, Excluded Jobs rows, and a feed file for import-feed. Built at test time in a temporary
folder from "Master Job Tracker - TEMPLATE.xlsx"; no candidate data, only example.com addresses.

Dates are fixed around FIXED_TODAY, the day the golden tests make tracker_tool believe it is (see fixed_today()).
"""
import contextlib, datetime as _real, io, os, re, types

import openpyxl

FIXED_TODAY = _real.date(2026, 11, 18)  # a Wednesday; the 2-working-day follow-up window is Mon 16 to Tue 17


class _SameKind(type):
    """isinstance(x, FixedDate) answers like isinstance(x, datetime.date), so the tool's own type checks see real dates as dates."""

    def __instancecheck__(cls, obj):
        return isinstance(obj, cls._real_class)


class FixedDate(_real.date, metaclass=_SameKind):
    _real_class = _real.date

    @classmethod
    def today(cls):
        return _real.date(FIXED_TODAY.year, FIXED_TODAY.month, FIXED_TODAY.day)


class FixedDateTime(_real.datetime, metaclass=_SameKind):
    _real_class = _real.datetime

    @classmethod
    def now(cls, tz=None):
        return _real.datetime(FIXED_TODAY.year, FIXED_TODAY.month, FIXED_TODAY.day, 10, 0, 0, tzinfo=tz)

    @classmethod
    def today(cls):
        return cls.now()


def fixed_datetime_module():
    """A stand-in for the datetime module whose date.today() and datetime.now() return FIXED_TODAY; everything else is the real module."""
    m = types.ModuleType("datetime_fixed")
    m.__dict__.update({k: getattr(_real, k) for k in dir(_real) if not k.startswith("__")})
    m.date, m.datetime = FixedDate, FixedDateTime
    return m


def day(offset):
    """FIXED_TODAY plus offset days, as YYYY-MM-DD."""
    return (FIXED_TODAY + _real.timedelta(days=offset)).isoformat()


os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform, whatever platform.json says (database mode)


def run(T, d, *args):
    """Run tracker_tool in-process with its tracker_path.txt and feed_path.txt inside d. Returns (exit code, printed output)."""
    saved = T.TRACKER_TXT, T.FEED_TXT
    T.TRACKER_TXT, T.FEED_TXT = os.path.join(d, "tracker_path.txt"), os.path.join(d, "feed_path.txt")
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = T.main(list(args))
    finally:
        T.TRACKER_TXT, T.FEED_TXT = saved
    return rc, buf.getvalue()


NAMES = ["Alex Morgan", "Jamie Patel", "Taylor Brooks", "Jordan Reyes", "Casey Nguyen", "Riley Carter", "Morgan Shah", "Avery Collins",
         "Quinn Foster", "Drew Kapoor", "Hayden Ellis", "Rowan Mehta", "Parker Lane", "Sydney Rao", "Emerson Hale", "Logan Iyer"]  # fictional


def _job(n, **cells):
    base = {"Job ID": f"JOB-{n}", "Priority": "Tier 2", "Source Portal": "LinkedIn", "Run Timestamp": f"{day(-1)} 09:00 MT",
            "Job Title": f"Cloud Engineer {n}", "Company": f"Client {n} Inc", "Staffing Company": f"Staffing {n} LLC",
            "Location / Work Arrangement": "Remote", "Hourly Rate": "$65/hr", "Rate Verified?": "No", "C2C Status": "C2C allowed",
            "Posted / Posting Age": "1 day", "Job URL": f"https://example.com/jobs/{n}", "Recruiter Name": NAMES[n % len(NAMES)],
            "Recruiter Email": NAMES[n % len(NAMES)].lower().replace(" ", ".") + "@example.com", "Recruiter Phone": "555-010-0000", "Pipeline Status": "REVIEW", "Date Found": day(-1),
            "Seniority": "Senior"}
    base.update(cells)
    return base


ROWS = [
    _job(1001, Notes=f"{day(-1)}: Apollo phone (mobile) added"),
    _job(1002, **{"Pipeline Status": "RESUME NEEDED", "Date Found": day(-2)}),
    _job(1003, **{"Pipeline Status": "RESUME CREATED", "Staffing Company": "Shared Staffing LLC", "Job Title": "Senior Cloud Engineer",
                  "Resume Filename": "Golden_Senior_Cloud_Engineer.docx", "Resume Path": "C:/Resumes/Cloud/Client 1003",
                  "Notes": f"{day(-4)}: Resume generated"}),
    _job(1004, **{"Pipeline Status": "EMAIL DRAFTED", "Email Drafted Date": f"{day(-3)} (resume attached)",
                  "Resume Filename": "Golden_Cloud_Engineer_1004.docx", "Resume Path": "C:/Resumes/Cloud/Client 1004",
                  "Notes": f"{day(-3)}: Situation 3, Version B\n\n{day(-3)}: Gmail thread abc1004"}),
    _job(1005, **{"Pipeline Status": "EMAIL DRAFTED", "Email Drafted Date": f"{day(-2)} (no resume)", "Email Sent Date": day(-1),
                  "Notes": f"{day(-2)}: Situation 2, Version A"}),
    _job(1006, **{"Pipeline Status": "APPLIED", "Applied Date": day(-6), "Email Drafted Date": f"{day(-8)} (resume attached)",
                  "Email Sent Date": day(-7), "Reply Date": day(-5), "Vendor Call Date": day(-6),
                  "Notes": f"{day(-6)}: Vendor call (recruiter called): Rate 70 C2C, client is a bank"}),
    _job(1007, **{"Pipeline Status": "SKIPPED", "Skip Reason": "manual: Rate too low",
                  "Notes": f"{day(-4)}: Skipped by me (was REVIEW): Rate too low"}),
    _job(1008, **{"Pipeline Status": "CLOSED", "Notes": f"{day(-9)}: Closed by the client"}),
    _job(1009, **{"Recruiter Email": "bob at example dot com", "Recruiter Phone": "call me", "Recruiter Name": "Bob (Talent)"}),
    _job(1010, **{"Pipeline Status": "SHORTLIST", "Source Portal": "Dice", "Date Found": day(-8)}),
    _job(1011, **{"Pipeline Status": "EMAIL DRAFTED", "Email Drafted Date": f"{day(-9)} (no resume)", "Email Sent Date": day(-8),
                  "Notes": f"{day(-9)}: Situation 1, Version C\n\n{day(-2)}: Follow-up sent: #1"}),
    _job(1012, **{"Staffing Company": "Shared Staffing LLC", "Job Title": "Cloud Engineer"}),
    _job(1013, **{"Pipeline Status": "SKIPPED", "Skip Reason": "W2 only"}),
]

RETIRED = [  # rows an older tracker may still hold in statuses extend-ranges retires
    _job(1020, **{"Pipeline Status": "CALL READY"}),
    _job(1021, **{"Pipeline Status": "VENDOR CALLED", "Vendor Call Date": day(-3)}),
    _job(1022, **{"Pipeline Status": "FOLLOW-UP", "Applied Date": day(-10)}),
]

MORE = [  # extra rows for the cases that need them: a second skip by me, and a sent job with a follow-up drafted but not sent
    _job(1030, **{"Pipeline Status": "SKIPPED", "Skip Reason": "manual: Onsite only",
                  "Notes": f"{day(-2)}: Skipped by me (was REVIEW): Onsite only"}),
    _job(1031, **{"Pipeline Status": "EMAIL DRAFTED", "Email Drafted Date": f"{day(-8)} (no resume)", "Email Sent Date": day(-7),
                  "Notes": f"{day(-8)}: Situation 1, Version A\n\n{day(-1)}: Follow-up #1 (no reply): Version A. Gmail thread fu1031"}),
]

EXCLUDED = [
    {"Date and Time of Run": f"{day(-40)} 09:00 MT", "Job Title": "Old excluded job"},
    {"Date and Time of Run": f"{day(-20)} 09:00 MT", "Job Title": "Older excluded job"},
    {"Date and Time of Run": f"{day(-1)} 09:00 MT", "Job Title": "Latest run's excluded job"},
]


def _fill(ws, rows):
    head = [c.value for c in ws[1]]
    for row in rows:
        r = ws.max_row + 1
        for k, v in row.items():
            if k in head:
                ws.cell(r, head.index(k) + 1).value = v


RESUME_DIR = os.path.join("Resumes", "Cloud", "Client 1002")  # created inside the temporary folder: set checks a Resume Path exists
RESUME_FILE = "Golden_Cloud_Engineer_1002.docx"  # an empty file in RESUME_DIR: set checks the Resume Filename is in that folder


def build_tracker(T, d, name="Golden Test", empty=False, retired=False, more=False, short_ranges=False):
    """The fixture tracker in d (and d/tracker_path.txt pointing at it), with d/RESUME_DIR created. empty=True: a new tracker with no
    jobs (for import-feed's first run). retired=True: also the RETIRED rows (for extend-ranges). more=True: also the MORE rows.
    short_ranges=True: the Master Tracker's filter and dropdowns end at row 1000, as in an older tracker (for extend-ranges). Returns
    its path."""
    rc, out = run(T, d, "init", "--name", name, "--folder", d)
    if rc != 0:
        raise RuntimeError("init failed: " + out)
    os.makedirs(os.path.join(d, RESUME_DIR), exist_ok=True)
    open(os.path.join(d, RESUME_DIR, RESUME_FILE), "wb").close()
    p = os.path.join(d, f"Master Job Tracker - {T.file_safe_name(name)}.xlsx")
    if empty:
        return p
    wb = openpyxl.load_workbook(p)
    rows = ROWS + (RETIRED if retired else []) + (MORE if more else [])
    _fill(wb[T.MASTER], rows)
    for row in rows:  # the JD Store keeps Job ID, Job Title, Full Job Description in its first three columns
        wb[T.JDS].append([row["Job ID"], row["Job Title"], f"Synthetic description for {row['Job ID']}: cloud platform work."])
    _fill(wb[T.EXCL], EXCLUDED)
    if short_ranges:
        _shorten(wb[T.MASTER], 1000)
    wb.save(p)
    return p


def _shorten(ws, end):
    """Ends the sheet's filter and dropdown ranges at row end."""
    from openpyxl.worksheet.cell_range import MultiCellRange
    cut = lambda ref: re.sub(r"^([A-Z]{1,3}\d+:[A-Z]{1,3})\d+$", lambda m: m.group(1) + str(end), str(ref))
    if ws.auto_filter.ref:
        ws.auto_filter.ref = cut(ws.auto_filter.ref)
    for dv in ws.data_validations.dataValidation:
        dv.sqref = MultiCellRange(" ".join(cut(r) for r in str(dv.sqref).split()))


def build_feed(T, d, numbers=(1012, 1014, 1015), name="Master Job Tracker - SHARED.xlsx"):
    """A feed like feed_builder.py writes: the template's sheets, one Master Tracker and one JD Store row per job."""
    p = os.path.join(d, name)
    wb = openpyxl.load_workbook(os.path.join(T.APP_FOLDER, T.TEMPLATE_NAME))
    for s in T.EXAMPLE_SHEETS:
        for r in reversed(T.example_rows(wb[s])):
            wb[s].delete_rows(r)
    _fill(wb[T.MASTER], [_job(n, **{"Priority": "Tier 1", "Date Found": day(0)}) for n in numbers])
    for n in numbers:
        wb[T.JDS].append([f"JOB-{n}", f"Cloud Engineer {n}", f"Feed description for JOB-{n}"])
    wb.save(p)
    return p
