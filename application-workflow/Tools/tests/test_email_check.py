"""Tests for email_check.py brief: it never suggests a line the check or the recruiter read flags, every ask is one
question, and wish lines go round robin from the owner's short set (weekday line only on its day). Offline.

  python Tools/tests/test_email_check.py      prints "all tests passed"
"""
import contextlib, io, os, re, sys
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import email_check as E

FAIL = []


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


def brief(date, count=20, jobs="JOB-1,JOB-2"):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        E.cmd_brief(SimpleNamespace(date=date, jobs=jobs, seed="", count=count))
    return buf.getvalue()


def test_no_banned_or_two_question_suggestions():
    for date in ("2026-12-14", "2026-12-16", "2026-12-18"):  # Monday, Wednesday, Friday
        lines = [l for l in brief(date).splitlines() if l.startswith("#")]
        for l in lines:
            low = l.lower()
            hit = [b for b in E.BANNED + E.STOCK_REACTION if b in low]
            check(f"{date}: no banned phrase in brief", not hit, f"{hit} in {l}")
            ask = l.split("ask=", 1)[1]
            check(f"{date}: ask is one question", not re.search(r",\s*and\s+(is|are|would|could|do|does|can)\b", ask), ask)


def test_wish_lines_round_robin_and_weekday():
    def intros(date):
        return re.findall(r'intro="([^"]+)"', brief(date, count=40))
    wed = intros("2026-12-16")
    check("Wednesday uses only the plain set", set(wed) <= set(E.INTRO_PLAIN), wed)
    check("round robin covers the whole set", set(wed) == set(E.INTRO_PLAIN), wed)
    check("round robin order", wed[:4] == E.INTRO_PLAIN, wed[:4])
    fri = intros("2026-12-18")
    check("Friday starts with Happy Friday", fri and fri[0] == "Happy Friday.", fri[:2])
    check("no Happy Monday on Friday", "Happy Monday." not in fri, fri)
    check("no Happy Friday on Monday", "Happy Friday." not in intros("2026-12-14"))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
