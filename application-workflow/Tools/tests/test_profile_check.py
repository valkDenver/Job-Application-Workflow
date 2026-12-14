"""Tests for Tools/profile_check.py and resume_check.py's profile reading. Offline; profiles are built from the template in a
temporary folder.

  python Tools/tests/test_profile_check.py      prints "all tests passed"
"""
import contextlib, datetime as dt, io, os, re, sys, tempfile
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import profile_check as P
import resume_check as R

FAIL = []
TEMPLATE = open(os.path.join(os.path.dirname(TOOLS), "Candidate Profile - TEMPLATE.txt"), encoding="utf-8").read()
TODAY = dt.date(2026, 11, 21)


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


def fill(txt, pairs):
    """Replaces each 'Label: <anything>' line, in order, with the given value; pairs = [(label, value), ...] applied to the next
    line with that label that has not been replaced yet."""
    lines = txt.splitlines()
    done = set()
    for label, value in pairs:
        for i, ln in enumerate(lines):
            if i not in done and ln.strip().startswith(label + ":"):
                lines[i] = f"{label}: {value}"
                done.add(i)
                break
    return "\n".join(lines) + "\n"


def employer(name, title, dates, domain="Telecom / Data"):
    return [("Employer / client name", name), ("Job title", title), ("Dates", dates), ("Domain", domain),
            ("Domain guidance", "Telecom; data platforms"), ("Seniority notes", "Senior ownership")]


def personal(linkedin=""):
    return [("Name", "Test Person"), ("Location", "Denver, CO"), ("Phone", "555-0100"), ("Email", "test@example.com"),
            ("LinkedIn", linkedin), ("Total experience", "Around 8 years in data")]


def three_employers():
    return (personal() + employer("Acme", "Senior Engineer", "Jan 2024 - Present") + employer("Beta", "Engineer", "Mar 2021 - Dec 2023")
            + employer("Gamma", "Analyst", "June 2018 - Feb 2021") + [("Seniority notes", ""), ("Resume template", ""),
                                                                    ("Education", ""), ("Certifications", "")])


def clean_unused(txt):
    """Blanks every remaining employer field the way a candidate leaves unused blocks: label with nothing after it."""
    out = []
    for ln in txt.splitlines():
        s = ln.strip()
        if any(s.startswith(f + ":") for f in P.EMPLOYER_FIELDS) and "[" in s:
            ln = s.split(":")[0] + ":"
        out.append(ln)
    return "\n".join(out) + "\n"


def write(d, txt):
    p = os.path.join(d, "Candidate Profile - Test.txt")
    open(p, "w", encoding="utf-8").write(txt)
    return p


def test_blank_fields_never_take_the_next_line():
    with tempfile.TemporaryDirectory() as d:
        path = write(d, clean_unused(fill(TEMPLATE, three_employers())))
        name, contact, want = R.profile_expectations(path)
        check("name", name == "Test Person", name)
        check("blank LinkedIn stays out of the contact line", contact == "Denver, CO | 555-0100 | test@example.com", contact)
        check("only the 3 employers in use", want == ["Acme | Senior Engineer | Jan 2024 - Present", "Beta | Engineer | Mar 2021 - Dec 2023",
                                                      "Gamma | Analyst | June 2018 - Feb 2021"], want)
        check("resume level passes", P.check_resume(P.read(path), TODAY) == [], P.check_resume(P.read(path), TODAY))


def test_template_text_and_missing_fields():
    p = P.parse(TEMPLATE)
    probs = P.check_resume(p, TODAY)
    for label in P.PERSONAL_REQUIRED:
        check("required reported: " + label, any(x.startswith(label + ":") for x in probs), probs)
    check("LinkedIn template text reported", any(x.startswith("LinkedIn:") for x in probs), probs)
    check("untouched template: no employer filled in", any(x.startswith("no employer filled in") for x in probs), probs)
    half = P.check_resume(P.parse(fill(TEMPLATE, [("Employer / client name", "Acme")])), TODAY)
    check("a started block reports its missing fields", any("Acme: Job title is missing" in x for x in half), half)
    txt = fill(TEMPLATE, personal("linkedin.com/in/test") + employer("Acme", "Engineer", "Jan 2024 - Present")
               + [("Domain guidance", "[left]"), ("Resume template", "fancy")])
    probs = P.check_resume(P.parse(clean_unused(txt)), TODAY)
    check("unknown template", any('Resume template "fancy"' in x for x in probs), probs)
    check("Education template text", any(x.startswith("Education:") for x in probs), probs)


def test_dates():
    def probs(*emps):
        pairs = personal()
        for e in emps:
            pairs += employer(*e)
        return P.check_resume(P.parse(clean_unused(fill(TEMPLATE, pairs + [("Resume template", ""), ("Education", ""), ("Certifications", "")]))), TODAY)
    check("good dates pass", probs(("A", "T", "Jan 2024 - Present"), ("B", "T", "Sept 2020 - Dec 2023")) == [],
          probs(("A", "T", "Jan 2024 - Present"), ("B", "T", "Sept 2020 - Dec 2023")))
    check("bad form", any("must look like" in x for x in probs(("A", "T", "2020 - 2023"),)))
    check("future", any("future" in x for x in probs(("A", "T", "Jan 2027 - Present"),)))
    check("start after end", any("start after" in x for x in probs(("A", "T", "Jan 2024 - Mar 2023"),)))
    check("order", any("most recent first" in x for x in probs(("A", "T", "Jan 2019 - Dec 2020"), ("B", "T", "Jan 2022 - Present"))))


def test_call_level():
    txt = clean_unused(fill(TEMPLATE, three_employers() + [
        ("Facts last confirmed on", "2026-10-01"), ("Education", "B.Tech, 2016"), ("Degree dates and place", "N/A"),
        ("Current employment status", "Contract ends 2026-11-28"), ("Availability / start date", "2026-11-01")]))
    blank, stale = P.check_call(P.parse(txt), TODAY)
    check("old confirmation date", any("51 days old" in x for x in stale), stale)
    check("date within 14 days", any("2026-11-28 is 7 day(s) away" in x for x in stale), stale)
    check("passed date", any("2026-11-01 has passed" in x for x in stale), stale)
    check("N/A is answered", not any(x.startswith("Degree dates and place") for x in blank), blank)
    check("filled is answered", not any(x.startswith("Education") for x in blank), blank)
    check("blank listed with its section", any(x.startswith("Work authorization (2. AUTHORIZATION)") for x in blank), blank)
    check("optional not listed", not any(x.startswith("Current compensation") for x in blank), blank)
    check("prefilled employer of record not listed", not any(x.startswith("Employer name") for x in blank), blank)
    blank, stale = P.check_call(P.parse(TEMPLATE), TODAY)
    check("missing confirmation date", any("missing" in x for x in stale), stale)


OLD_EOR = """4. MY EMPLOYER OF RECORD (the employer I work through; spoken only; write N/A if you contract directly)
Employer name: Valk Technologies Inc
Relationship: W-2 employee
Contract structure: Yes
Employer contact for vendors: Gowtham K
Who negotiates rate and signs: Employer
What may be said before an offer: relationship Yes

"""


def test_employer_of_record_layout():
    check("template layout passes", P.check_employer_of_record(P.parse(TEMPLATE)) == [], P.check_employer_of_record(P.parse(TEMPLATE)))
    new_eor = re.search(r"4\. MY EMPLOYER OF RECORD.*?\n\n", TEMPLATE, re.S).group(0)
    old = TEMPLATE.replace(new_eor, OLD_EOR, 1)
    probs = P.check_employer_of_record(P.parse(old))
    check("old layout reported", len(probs) == 1 and "old layout" in probs[0] and "Relationship" in probs[0]
          and "Employer contact name" in probs[0], probs)
    _, stale = P.check_call(P.parse(old), TODAY)
    check("old layout is a STALE line at call level", any(x.startswith("Employer of Record: old layout") for x in stale), stale)
    check("resume level ignores it", not any("Employer of Record" in x for x in P.check_resume(P.parse(old), TODAY)))
    other = new_eor.replace("Valk Technologies Inc", "Other Corp").replace("Gowtham K", "Someone Else")
    check("a different employer with the template's fields passes", P.check_employer_of_record(P.parse(TEMPLATE.replace(new_eor, other, 1))) == [])
    unnumbered = P.check_employer_of_record(P.parse(TEMPLATE.replace(new_eor, OLD_EOR[3:], 1)))
    check("older unnumbered heading is still read", len(unnumbered) == 1 and "old layout" in unnumbered[0], unnumbered)
    gone = P.check_employer_of_record(P.parse(TEMPLATE.replace(new_eor, "", 1)))
    check("missing section reported", len(gone) == 1 and "missing" in gone[0], gone)


def test_multi_line_values_and_date_forms():
    txt = clean_unused(fill(TEMPLATE, three_employers()))
    # Domain guidance written one area per line (the template invites it), and a dash-list under Where each job was worked
    txt = txt.replace("Domain guidance: Telecom; data platforms", "Domain guidance:\nTelecom\nData platforms", 1)
    txt = re.sub(r"Where each job was worked: \[[^\n]*\]", "Where each job was worked:\n- Acme: US remote\n- Beta: India", txt)
    txt = txt.replace("Dates: Mar 2021 - Dec 2023", "Dates: Mar 2021-Dec 2023").replace("Dates: Jan 2024 - Present", "Dates: Jan 2024 to Present")
    p = P.parse(txt)
    check("one-per-line Domain guidance is read", p["employers"][0]["Domain guidance"] == "Telecom; Data platforms", p["employers"][0])
    check("dash-list continuation is read", any(
        lbl == "Where each job was worked" and v == "Acme: US remote; Beta: India" for _, lbl, v in p["call"]), p["call"][:6])
    check("unspaced dash and 'to' dates pass", P.check_resume(p, TODAY) == [], P.check_resume(p, TODAY))
    blank, _ = P.check_call(p, TODAY)
    check("multi-line fact is not BLANK", not any(x.startswith("Where each job was worked") for x in blank), blank)
    p2 = P.parse("PERSONAL DETAILS\nName: A B\nLinkedIn:\nTotal experience: 8 years\n")
    check("a blank field still stays blank", p2["fields"]["LinkedIn"] == "" and p2["fields"]["Total experience"] == "8 years", p2["fields"])
    p3 = P.parse("PERSONAL DETAILS\nName: A B\nEducation: [Only if you want it]\nB.Tech, 2016\n")
    check("a continuation replaces template text", p3["fields"]["Education"] == "B.Tech, 2016" and "Education" not in p3["placeholders"], p3)
    # One indented line per job, each with a colon (as the TestSample profile writes it): still one answer, not new fields
    txt4 = re.sub(r"Where each job was worked: \[[^\n]*\]", "Where each job was worked:\n"
                  "  Acme, Jan 2024 - Present: US (OPT, now STEM OPT)\n  Beta, Mar 2021 - Dec 2023: India, offshore for US clients", 
                  clean_unused(fill(TEMPLATE, three_employers())))
    p4 = P.parse(txt4)
    check("indented lines with a colon continue the fact", any(lbl == "Where each job was worked" and v ==
          "Acme, Jan 2024 - Present: US (OPT, now STEM OPT); Beta, Mar 2021 - Dec 2023: India, offshore for US clients"
          for _, lbl, v in p4["call"]), p4["call"][:8])
    check("indented lines are not new facts", not any(lbl.startswith(("Acme", "Beta")) for _, lbl, _v in p4["call"]))
    blank4, _ = P.check_call(p4, TODAY)
    check("the indented fact is not BLANK", not any(x.startswith("Where each job was worked") for x in blank4), blank4)
    check("nothing is missing from the template", P.check_template(p4) == [], P.check_template(p4))



def test_compared_with_the_template():
    full = clean_unused(fill(TEMPLATE, three_employers()))
    p = P.parse(full)
    check("a profile made from the template misses nothing", P.check_template(p) == [], P.check_template(p))
    check("the template's instruction sentences are not fields", P.check_template(P.parse(TEMPLATE)) == [])
    old = "\n".join(ln for ln in full.splitlines()
                    if not ln.startswith(("Resume template:", "Sponsorship needed now or in the future:", "Reference 2 - contact:")))
    got = P.check_template(P.parse(old))
    check("fields the template gained later are listed, in the template's order",
          got == [("RESUME LAYOUT", "Resume template"), ("2. AUTHORIZATION", "Sponsorship needed now or in the future"),
                  ("REFERENCES FOR MY TWO MOST RECENT PROJECTS", "Reference 2 - contact")], got)
    check("the resume level leaves out the Vendor Call Facts", P.check_template(P.parse(old), level="resume") == [("RESUME LAYOUT", "Resume template")])
    tpl = P.parse(TEMPLATE.replace("Seniority notes: [How senior", "Team size: [How many]\nSeniority notes: [How senior", 1))
    got = P.check_template(p, template=tpl)
    check("a new employer field is asked once, for the employer blocks", got == [("EMPLOYER blocks", "Team size")], got)
    with tempfile.TemporaryDirectory() as d:
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = P.main([write(d, old), "--level", "call"])
        check("main prints MISSING lines and exits 1", rc == 1 and "MISSING  2. AUTHORIZATION: Sponsorship needed now or in the future" in buf.getvalue(), buf.getvalue())

def test_lines_are_what_main_prints():
    for txt in (TEMPLATE, clean_unused(fill(TEMPLATE, three_employers()))):
        with tempfile.TemporaryDirectory() as d:
            for level in ("resume", "call"):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = P.main([write(d, txt), "--level", level])
                printed = buf.getvalue().splitlines()
                check(f"lines() is main()'s output after the Profile line ({level})", printed[1:] == P.lines(txt, level) and printed[0].startswith("Profile: "))
                check("the exit code follows the lines", rc == int(any(l.startswith(("FIX", "STALE", "BLANK", "MISSING")) for l in printed)))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
