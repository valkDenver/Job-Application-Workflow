"""Helper for Module 04 (Recruiter Email). Standard library only; works on any machine with Python 3.

Usage:
  python email_check.py brief --count N --jobs JOB-1,JOB-2 [--date YYYY-MM-DD] [--seed TEXT]
      Suggests an extra (a wish line, an interest sentence, or neither), a sign-off and an ask for each
      of N emails. Suggestions only: each recruiter gets one email, so repeats are fine.
      --jobs makes two runs on the same day get different plans. The model writes the actual wording.

  python email_check.py check EMAIL.txt --years "8+ years" --tools "PeopleCode,Application Engine,Integration Broker"
        [--primary "Rancher"] [--min 50] [--max 80] [--no-resume | --resume-offer]
      Checks one email (plain text: greeting, body, sign-off word, first name, email address).
      Fails when the years wording or the tools are missing, the email is over --max words,
      a banned phrase or character is used, the shape is wrong, the body asks more than one
      question, or the opening sentence (after any
      wish line) starts with a tool or a years figure instead of the role. Under --min is only a NOTE:
      a short email stays short and is never padded.
      --primary TOOL   the JD's main must-have technology: fails when the email does not name it.
      Tools count only in a sentence where I used them ("I've run ..."), not in an interest sentence.
      --years none     skips the years check (the JD gave no years and no total is used).
      --no-resume      fails on any resume or attachment wording.
      --resume-offer   allows one sentence offering the resume (the posting asked for it) but no
                       attachment wording.

  python email_check.py batch EMAIL1.txt EMAIL2.txt ...
      Fails only two emails of one run that are near-copies (most sentences the same). Each recruiter
      gets one email, so repeated phrases across a run are fine.

  python email_check.py bundle EMAIL1.txt EMAIL2.txt ...
      Prints the finished emails in one block for the recruiter read (Module 04 Section 6B Step 5).

Exit code 0 = all good, 1 = something to fix (the lines starting with FAIL say what).
"""
import argparse
import datetime
import random
import re
import sys

INTRO_PLAIN = [
    "Hope your week is going well.", "Hope you're having a good week.", "Hope your day is going well.",
    "Hope you're doing well.", "Hope you're having a smooth week.", "Hope all is well on your end.",
    "Hope the week's treating you well.", "Hope you're having a productive week.", "Hope things are going well.",
    "Hope your day's been a good one.", "Hope you're having a steady week.",
    "Hope things are moving along well on your side.", "Hope the day is treating you well.",
    "Hope work is going well.",
]
# Lines that name a part of the week, offered only on the days they fit (weekday(): Monday=0 ... Sunday=6).
INTRO_EARLY_WEEK = ["Hope you're settling into the week well.", "Hope the week's off to a good start."]  # Mon, Tue
INTRO_LATE_WEEK = ["Hope your week's been good so far.", "Hope the week's been kind so far.",
                   "Hope you've had a good week so far."]  # Wed, Thu, Fri
INTRO_MONDAY = ["Happy Monday.", "Happy Monday, hope the week is off to a good start."]
INTRO_FRIDAY = ["Happy Friday.", "Hope your week's been good."]
SIGNOFFS = [
    "Thanks", "Best", "Talk soon", "Appreciate it", "Cheers", "Take care", "Thanks a lot", "All the best",
    "Speak soon", "Chat soon", "Thanks for your time",
]
# Each ask is ONE short plain question. No promise added after it ("I'll make it fit", "I'll go from there").
ASKS = [
    "is there a good time this week for a quick call",
    "what's the best way to connect",
    "is the role still open, and is a quick call possible",
    "what's the next step on their side",
    "when's a good time to call",
    "does a call or email work better for them",
    "do they have a few minutes this week to talk",
    "could we do a short call to go over the details",
    "are they free for a quick call this week or early next",
    "would they be open to a quick call",
    "is a 10-minute call possible sometime soon",
    "what time usually works best to reach them",
]
# Each email gets at most one of these; a wish line and an interest sentence together read as filler.
# An interest line is rare (about 1 email in 5): most emails read better without one.
EXTRAS = ["wish line", "neither", "interest sentence", "neither", "wish line"]

BANNED = [
    "hope this finds you well", "i am writing to", "i'm writing about", "i am writing about", "i wanted to reach out", "i am excited", "i'm excited",
    "great fit", "leverage", "utilize", "proven track record", "dynamic", "passionate", "esteemed", "synergy",
    "do not hesitate", "please find attached", "at your earliest convenience", "look forward to the opportunity",
    "just following up", "bumping this", "circling back", "per my last email", "touching base", "as per",
    "trust everything", "thank you for reading", "thanks for the introduction", "learn more",
    "go from there", "make it fit", "fit around your schedule", "confirm right away", "not just",
    "part i'd enjoy most", "part i would enjoy most", "kind of work i enjoy", "right up my alley",
]
# A claim is a first-person sentence about work done ("I've run ...", "At Optum I built ..."). Not a claim: an
# interest line ("... is work I enjoy") or the sentence that names the role ("I saw your post for the GCP ... role").
FIRST_PERSON = re.compile(r"\b(I|I've|I'm|my)\b", re.I)
INTEREST = re.compile(r"\b(enjoy|I like|I'd like|love|interests? me|appeals? to me)\b", re.I)
# "the GCP Platform Engineer role", "your post": the role's name is not a claim, so it is cut out before checking.
ROLE_PHRASE = re.compile(r"\b(the|your|this)\b[^?!,]*?\b(role|position|opening|posting|post|contract)\b", re.I)


def claim_text(sentence):
    """The part of a sentence that claims experience, or '' when it is not a claim."""
    if not FIRST_PERSON.search(sentence) or INTEREST.search(sentence):
        return ""
    return ROLE_PHRASE.sub(" ", sentence)


def has_tool(text, tool):
    """Whole-word match, so ".NET" does not match "ASP.NET" and "Java" does not match "JavaScript"."""
    return re.search(r"(?<![\w.])" + re.escape(tool.lower()) + r"(?![\w])", text.lower()) is not None


def is_claim(sentence, tool):
    return has_tool(claim_text(sentence), tool)


RESUME_LIST = re.compile(r"\bworked (?:with|on) [^.?!,]{1,40}(?:, [^.?!,]{1,40})+,? and [^.?!,]{1,40}? on (?:the )?[a-z]",
                         re.I)
STOCK_REACTION = ["caught my eye", "stood out", "caught my attention", "jumped out", "stuck with me", "resonated",
                  "stands out to me", "got my attention", "feels familiar", "familiar territory", "right up my alley"]


def words(text):
    return re.findall(r"[A-Za-z0-9'+/#.\-]+", text)


def parse_email(text):
    lines = [l.rstrip() for l in text.strip().splitlines()]
    nonempty = [i for i, l in enumerate(lines) if l.strip()]
    if len(nonempty) < 5:
        return None
    greeting = lines[nonempty[0]].strip()
    email_line = lines[nonempty[-1]].strip()
    name_line = lines[nonempty[-2]].strip()
    signoff_line = lines[nonempty[-3]].strip()
    body_lines = lines[nonempty[0] + 1: nonempty[-3]]
    body = "\n".join(body_lines).strip()
    return greeting, body, signoff_line, name_line, email_line


def sentences(body):
    flat = re.sub(r"\s+", " ", body)
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+", flat) if s.strip()]


def cmd_brief(a):
    d = datetime.date.fromisoformat(a.date) if a.date else datetime.date.today()
    jobs = ",".join(sorted(j.strip().upper() for j in (a.jobs or "").split(",") if j.strip()))
    rng = random.Random(f"{d.isoformat()}|{jobs}|{a.seed or ''}")
    wd = d.weekday()
    special = INTRO_MONDAY if wd == 0 else INTRO_FRIDAY if wd == 4 else []
    plain = INTRO_PLAIN + (INTRO_EARLY_WEEK if wd in (0, 1) else INTRO_LATE_WEEK if wd in (2, 3, 4) else [])
    rng.shuffle(plain)
    intros = (special[:2] if special else []) + plain
    signs, asks, extras = SIGNOFFS[:], ASKS[:], EXTRAS[:]
    for lst in (signs, asks, extras):
        rng.shuffle(lst)

    print(f"Date {d.isoformat()} ({d.strftime('%A')}). One line per email: a suggestion, not a rule.")
    print("Each recruiter gets only one email, so repeats across the run are fine; only avoid near-copies.")
    print("The ask is one short plain question in your own words, with nothing promised after it.")
    if not jobs:
        print("NOTE: pass --jobs with this run's Job IDs, or a second run today gets the same plan.")
    wishes = 0
    for i in range(a.count):
        extra = extras[i % len(extras)]
        intro = "none"
        if extra == "wish line":
            intro = f'"{intros[wishes % len(intros)]}"'
            wishes += 1
        ask = asks[i % len(asks)]
        if wd in (3, 4):  # Thursday or Friday: "this week" is nearly over
            ask = ask.replace("this week or early next", "early next week").replace("this week", "early next week")
        print(f"#{i+1}: extra={extra} | intro={intro} | sign-off=\"{signs[i % len(signs)]}\" | ask={ask}")


def cmd_check(a):
    text = open(a.file, encoding="utf-8").read()
    p = parse_email(text)
    fails = []
    if not p:
        print("FAIL: could not read the email (need greeting, body, sign-off word, first name, email address).")
        return 1
    greeting, body, signoff, name, email = p
    low = text.lower()
    if not re.match(r"^Hi( [A-Z][\w'-]+)?,$", greeting):
        fails.append(f"greeting should be 'Hi Name,' or 'Hi,' (found '{greeting}')")
    if "@" not in email or len(name.split()) != 1 or not signoff.endswith(","):
        fails.append("closing block should be: sign-off word with comma, first name alone, then email address")
    n = len(words(body))
    notes = []
    if n > a.max:
        fails.append(f"body is {n} words; needs {a.min} to {a.max}")
    elif n < a.min:
        notes.append(f"body is {n} words, under {a.min}: fine when it is short by design; never pad it")
    paras = [b for b in re.split(r"\n\s*\n", body) if b.strip()]
    if not 2 <= len(paras) <= 3:
        fails.append(f"body has {len(paras)} paragraphs; needs 2 to 3")
    if a.years and a.years.lower() != "none":
        m = re.search(r"(\d+(?:\.\d+)?)", a.years)  # "about 2.5 years" keeps its decimal
        num = m.group(1) if m else a.years
        # "6+ years of Kafka" or "around 9 years in data engineering, 6+ of them with Kafka"
        if not re.search(rf"\b{re.escape(num)}\s*\+?\s*(?:plus\s+)?(?:years?\b|of (?:them|those|that)\b)", body, re.I):
            fails.append(f"years claim '{a.years}' is missing from the body")
    elif not a.years:
        fails.append("pass --years (use --years none if the JD gives no years and no total is stated)")
    if a.tools:
        tools = [t.strip() for t in a.tools.split(",") if t.strip()]
        found = [t for t in tools if has_tool(body, t)]
        need = min(2, len(tools))
        if len(found) < need:
            fails.append(f"only {len(found)} of the JD tools found in the body ({', '.join(found) or 'none'}); needs at least {need}")
        # A tool counts as claimed only in a sentence where I used it, not in an interest sentence.
        claimed = [t for t in found if any(is_claim(x, t) for x in sentences(body))]
        if found and len(claimed) < need:
            fails.append("the JD tools are named but not claimed: put them in a sentence where you used them "
                         f"(\"I've run / built / used ...\"); claimed: {', '.join(claimed) or 'none'}")
        if len(tools) > 3:
            fails.append("pass at most 3 tools; the email names at most 3")
    else:
        fails.append("pass --tools with the 2 or 3 JD tools the email must name")
    if a.primary and not any(is_claim(x, a.primary) for x in sentences(body)):
        fails.append(f"the JD's main must-have '{a.primary}' is not claimed (naming it in the role title does not "
                     "count): claim it in a sentence where you used it (technologies come from the JD)")
    if body.count("?") > 1:
        fails.append(f"the body asks {body.count('?')} questions: the ask is the only question in the email")
    # Role first: the opening sentence (after any wish line) says why I am writing, with a person as its subject.
    sents = sentences(body)
    if sents and re.match(r"(hope|happy)\b", sents[0], re.I):
        sents = sents[1:]
    if sents:
        first = sents[0].lower()
        tools_l = [t.strip().lower() for t in (a.tools or "").split(",") if t.strip()]
        if re.match(r"[\d(]", first) or any(first.startswith(t) for t in tools_l):
            fails.append("the email opens with a tool or a years figure: open with the role or why you are writing "
                         f"('{sents[0][:50]}')")
    for ph in BANNED:
        if re.search(r"\b" + re.escape(ph) + r"\b", low):
            fails.append(f"banned phrase: '{ph}'")
    if "—" in text or ";" in text:
        fails.append("em dash or semicolon found")
    if re.search(r"^\s*([-*•]|\d+\.)\s", body, re.M) or "**" in text:
        fails.append("bullets or bold found")
    if text.count("!") > 1:
        fails.append("more than one exclamation mark")
    if re.search(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b", text) or "linkedin.com" in low:
        fails.append("phone number or LinkedIn link found")
    # A job title in the role's name ("the Senior Full Stack Software Engineer role") is not my own title.
    if re.search(r"\b(senior )?software engineer\b|\blead engineer\b|\bprincipal\b", ROLE_PHRASE.sub(" ", body).lower()):
        fails.append("own job title or seniority mentioned")
    if a.no_resume and re.search(r"\b(resume|résumé|cv|attached|attachment)\b", low):
        fails.append("resume or attachment wording in a no-resume email")
    if a.resume_offer:
        if re.search(r"\b(attached|attachment|attaching)\b", low):
            fails.append("attachment wording in an email with no attachment (offer the resume, do not claim it is attached)")
        offers = [s for s in sentences(body) if re.search(r"\b(resume|résumé|cv)\b", s, re.I)]
        if len(offers) > 1:
            fails.append(f"the resume comes up in {len(offers)} sentences; offer it once")
    # "worked with A, B and C on <noun phrase>" reads like a resume bullet: say the task with a verb instead.
    m = RESUME_LIST.search(body)
    if m:
        fails.append(f"resume-style tool list ('{m.group(0)[:70]}'): say what you did with them instead, "
                     "for example 'I used Calypso and SQL to work through trade breaks'")
    hits = [s for s in STOCK_REACTION if s in low]
    if len(hits) > 1:
        fails.append(f"more than one stock reaction phrase: {', '.join(hits)}")
    for f in fails:
        print("FAIL:", f)
    for x in notes:
        print("NOTE:", x)
    if not fails:
        print(f"OK: {n} words, {len(paras)} paragraphs, years and tools present.")
    return 1 if fails else 0


def cmd_batch(a):
    """Each recruiter gets only one email, so repeated phrases across a run are fine.
    Only two emails that are near-copies of each other fail."""
    items = []
    for f in a.files:
        p = parse_email(open(f, encoding="utf-8").read())
        if not p:
            print(f"FAIL: could not read {f}")
            return 1
        greeting, body, signoff, name, email = p
        items.append(dict(f=f, sents=[x.lower() for x in sentences(body)], low=body.lower()))

    def jac(x, y):
        a_, b_ = set(re.findall(r"\w+", x)), set(re.findall(r"\w+", y))
        return len(a_ & b_) / max(1, len(a_ | b_))

    fails = 0
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            A, B = items[i], items[j]
            same = len(set(A["sents"]) & set(B["sents"]))
            if jac(A["low"], B["low"]) >= 0.7 or same >= max(2, min(len(A["sents"]), len(B["sents"])) // 2 + 1):
                print(f"FAIL: {A['f']} vs {B['f']}: near-copy ({same} identical sentences); rewrite one of them")
                fails += 1
    if not fails:
        print(f"OK: no near-copies among {len(items)} emails.")
    return 1 if fails else 0


def cmd_bundle(a):
    """Print the finished emails of a run in one block for the recruiter read (Module 04 Section 6B Step 5).
    Only the emails, nothing else, so the reader judges each one the way a recruiter would."""
    for n, f in enumerate(a.files, 1):
        print(f"===== Email {n} ({f})")
        print(open(f, encoding="utf-8").read().strip())
        print()
    print("For each email: human, borderline or AI-written? Quote the exact sentence that gives it away.")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Module 04 helper")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("brief")
    b.add_argument("--count", type=int, required=True)
    b.add_argument("--date")
    b.add_argument("--jobs", help="this run's Job IDs, comma-separated")
    b.add_argument("--seed")
    c = sub.add_parser("check")
    c.add_argument("file")
    c.add_argument("--years")
    c.add_argument("--tools")
    c.add_argument("--primary", help="the JD's main must-have technology; the email must claim it")
    c.add_argument("--min", type=int, default=50)
    c.add_argument("--max", type=int, default=80)
    g = c.add_mutually_exclusive_group()
    g.add_argument("--no-resume", action="store_true")
    g.add_argument("--resume-offer", action="store_true")
    t = sub.add_parser("batch")
    t.add_argument("files", nargs="+")
    u = sub.add_parser("bundle")
    u.add_argument("files", nargs="+")
    a = ap.parse_args()
    sys.exit({"brief": lambda x: cmd_brief(x) or 0, "check": cmd_check, "batch": cmd_batch, "bundle": cmd_bundle}[a.cmd](a))


if __name__ == "__main__":
    main()
