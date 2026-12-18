"""Helper for Module 04 (Recruiter Email). Standard library only; works on any machine with Python 3.

Usage:
  python email_check.py brief --count N --jobs JOB-1,JOB-2 [--date YYYY-MM-DD] [--seed TEXT]
      Hands out a different extra (a wish line, an interest sentence, or neither), sign-off, ask style,
      email shape, years wording and duty pick to each of N emails, so a batch does not read alike.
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
      Checks that the emails of one run do not share a wish line, opening, sign-off, ask wording,
      years wording or a stock reaction phrase. The opening is the sentence that names the role
      (after any wish line). With more emails than the brief's years wordings, a years wording may
      repeat when the rest of its sentence differs. Past 15 emails the opening's first two words,
      the sign-off and the ask may repeat, but never together and never as a near-copy.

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
# Every shape names the role first: an email that opens with a tool or a years figure reads like a resume summary.
SHAPES = [
    "role mention, fit, then a one-line interest sentence or JD detail, ask",
    "role mention, fit with years and tools, ask",
    "why you are writing, fit, ask",
    "role mention with the years in the same opening sentence, tools, ask",
    "short role mention, fit paragraph, one-line ask",
    "role mention and where you saw it, fit with years and tools, ask",
    "two-line note: role and fit in one sentence, then the ask",
    "role mention, one detail from the JD, fit, ask",
    "role mention, tools, then the years in a short sentence of their own, ask",
]
# Each email gets at most one of these; a wish line and an interest sentence together read as filler.
EXTRAS = ["wish line", "interest sentence", "neither"]
# Plain wordings only: twisted ones ("It's been N years now in X for me", "N+ years under my belt") read as forced.
YEARS_STYLES = [
    "I have N+ years of X", "I've been working in X for N+ years", "I've spent N+ years in X",
    "I've done X for N+ years", "I've worked in X for N+ years",
]

BANNED = [
    "hope this finds you well", "i am writing to", "i wanted to reach out", "i am excited", "i'm excited",
    "great fit", "leverage", "utilize", "proven track record", "dynamic", "passionate", "esteemed", "synergy",
    "do not hesitate", "please find attached", "at your earliest convenience", "look forward to the opportunity",
    "just following up", "bumping this", "circling back", "per my last email", "touching base", "as per",
    "trust everything", "thank you for reading", "thanks for the introduction", "learn more",
    "go from there", "make it fit", "fit around your schedule", "confirm right away", "not just",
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
    signs, asks, shapes, ystyles = SIGNOFFS[:], ASKS[:], SHAPES[:], YEARS_STYLES[:]
    extras = EXTRAS[:]
    for lst in (signs, asks, shapes, ystyles, extras):
        rng.shuffle(lst)

    def pick(lst, i):
        # Past the end of a list the brief would hand out a repeat: say so, so the model writes a new one.
        return lst[i % len(lst)] + (" (REPEAT: write your own, different from the others)" if i >= len(lst) else "")

    print(f"Date {d.isoformat()} ({d.strftime('%A')}). One line per email. The model writes the wording.")
    print("The ask is one short plain question in your own words, with nothing promised after it.")
    if not jobs:
        print("NOTE: pass --jobs with this run's Job IDs, or a second run today gets the same plan.")
    def ystyle(i):
        # Only a few plain wordings exist, so they may repeat; the rest of the sentence must then differ.
        s_ = ystyles[i % len(ystyles)]
        return s_ + (" (repeat allowed: build the rest of the sentence differently)" if i >= len(ystyles) else "")

    wishes = 0
    for i in range(a.count):
        seed = rng.randint(1, 99)
        extra = extras[i % len(extras)]  # only 3 choices, meant to cycle
        intro = "none"
        if extra == "wish line":  # counted among the wish-line emails only
            intro = f'"{pick(intros, wishes)}"'
            wishes += 1
        # Past 15 emails sign-offs may repeat (Module 04 Section 6B), so they are not marked then.
        sign = pick(signs, i) if a.count <= 15 else signs[i % len(signs)]
        ask = pick(asks, i) if a.count <= 15 else asks[i % len(asks)]
        if wd in (3, 4):  # Thursday or Friday: "this week" is nearly over
            ask = ask.replace("this week or early next", "early next week").replace("this week", "early next week")
        print(f"#{i+1}: extra={extra} | intro={intro} | sign-off=\"{sign}\" | ask={ask} | "
              f"shape={pick(shapes, i)} | years-wording={ystyle(i)} | duty-seed={seed} "
              f"(JD duty number = (seed mod (duties - 1)) + 2: never the first; with one duty, use it)")
    short = [f"{len(lst)} {name}" for name, lst in (("asks", ASKS), ("shapes", SHAPES), ("sign-offs", SIGNOFFS)) if a.count > len(lst)
             and not (lst in (SIGNOFFS, ASKS) and a.count > 15)]
    if short:
        print(f"NOTE: {a.count} emails but only {', '.join(short)}: the lines marked REPEAT need your own new "
              "wording, different from every other email in the run (past 15 emails, sign-offs and asks may "
              "repeat, but never together with the same wish line or opening words).")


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
        if not re.search(rf"\b{re.escape(num)}\s*\+?\s*(?:plus\s+)?years?\b", body, re.I):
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
    items = []
    for f in a.files:
        p = parse_email(open(f, encoding="utf-8").read())
        if not p:
            print(f"FAIL: could not read {f}")
            return 1
        greeting, body, signoff, name, email = p
        s = sentences(body)
        # The wish line ("Hope...", "Happy Friday") is not the opening: the opening is the sentence that names the role.
        wish = s[0].lower() if s and re.match(r"(hope|happy)\b", s[0], re.I) else ""
        opening = (s[1] if wish and len(s) > 1 else s[0] if s and not wish else "").lower()
        items.append(dict(f=f, wish=wish, opening=opening, first2=" ".join(opening.split()[:2]),
                          signoff=signoff.lower(), last=next((x for x in reversed(s) if "?" in x), s[-1] if s else "").lower(),
                          low=body.lower(),
                          years=_years_snippet(body), ysent=_years_sentence(body)))
    fails = 0
    # Past 15 emails the natural choices run out (each recruiter sees only one email): the opening's first
    # two words, the sign-off and the ask may then repeat, but never together, and never a near-copy.
    big = len(items) > 15

    def jac(x, y):
        a_, b_ = set(re.findall(r"\w+", x)), set(re.findall(r"\w+", y))
        return len(a_ & b_) / max(1, len(a_ | b_))

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            A, B = items[i], items[j]
            pair = f"{A['f']} vs {B['f']}"
            same_wish = bool(A["wish"]) and A["wish"] == B["wish"]
            same_first2 = bool(A["first2"]) and A["first2"] == B["first2"]
            similar_ask = jac(A["last"], B["last"]) >= 0.6
            found = []
            if same_wish:
                found.append("same wish line")
            if A["opening"] and A["opening"] == B["opening"]:
                found.append("same opening sentence")
            elif same_first2 and (not big or jac(A["opening"], B["opening"]) >= 0.6 or similar_ask):
                found.append("same first two words in the opening line")
            if A["signoff"] == B["signoff"] and (not big or same_wish or similar_ask):
                found.append("same sign-off")
            if similar_ask and (not big or same_wish or same_first2):
                found.append("ask wording too similar")
            for label in found:
                print(f"FAIL: {pair}: {label}")
                fails += 1
            if A["years"] and A["years"] == B["years"] and (
                    len(items) <= len(YEARS_STYLES) or jac(A["ysent"], B["ysent"]) >= 0.5):
                print(f"FAIL: {pair}: same years wording ('{A['years']}')")
                fails += 1
    for s in STOCK_REACTION:
        users = [it["f"] for it in items if s in it["low"]]
        if len(users) > 1:
            print(f"FAIL: stock phrase '{s}' used in more than one email: {', '.join(users)}")
            fails += 1
    if not fails:
        print(f"OK: {len(items)} emails are different enough from each other.")
    return 1 if fails else 0


def _years_sentence(body):
    for s in sentences(body):
        if re.search(r"\d+\s*\+?\s*years?", s, re.I):
            return s.lower()
    return ""


def _years_snippet(body):
    m = re.search(r"((?:\w+\s+){0,3})\d+\s*\+?\s*years?", body, re.I)
    return re.sub(r"\d+", "N", m.group(0).lower()) if m else ""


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
    a = ap.parse_args()
    sys.exit({"brief": lambda x: cmd_brief(x) or 0, "check": cmd_check, "batch": cmd_batch}[a.cmd](a))


if __name__ == "__main__":
    main()
