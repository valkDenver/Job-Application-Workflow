"""Every filter in the tracker viewer shows a hint on hover.

Static checks of the page text: each filter group (a <div class="fg"> in the filter bar) has a label, and that label carries a
non-empty title (the hover hint). The text boxes and the Sort list carry a title too, as do the More and Reset buttons and the chips
the page builds itself for Unseen and Recruiter has. The hints are not checked word for word, so they can be reworded freely; a new
filter added without a hint fails this test.

  python Tools/tests/test_viewer_hints.py      prints "all tests passed"
"""
import html, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(os.path.dirname(HERE), "Job Tracker Viewer.html")
FAIL = []

# The filters the bar has today; the test also finds any others on its own.
EXPECTED = ["Search", "Sort", "Unseen", "Priority", "Niche", "Status", "Skipped", "Portal", "C2C", "Industries", "Industry fit", "Rate",
            "Industry need", "Work arrangement", "Flags", "Recruiter has", "Resume path", "Date from", "Min rate $"]


def check(name, ok):
    print(("ok    " if ok else "FAIL  ") + name)
    if not ok:
        FAIL.append(name)


def attr(tag, name):
    m = re.search(r'\s%s="([^"]*)"' % re.escape(name), tag)
    return html.unescape(m.group(1)).strip() if m else None


def main():
    s = open(PAGE, encoding="utf-8").read()
    m = re.search(r'<div class="filters" id="filters">(.*?)\n</div>\n<div class="panes">', s, re.S)
    check("the filter bar is found", bool(m))
    if not m:
        return
    bar = m.group(1)
    groups = re.findall(r'<div class="fg[^"]*"[^>]*>(.*?)</div>(?=\s*\n)', bar)
    labels = {}
    for g in groups:
        lab = re.search(r'(<label class="f"[^>]*>)(.*?)</label>', g)
        if not lab:
            continue
        labels[html.unescape(lab.group(2)).strip()] = (lab.group(1), g)
    for name in EXPECTED:
        check(f"the filter bar has the {name!r} filter", name in labels)
    for name, (tag, g) in labels.items():
        tip = attr(tag, "title")
        check(f"the {name!r} label has a hover hint", bool(tip) and len(tip) >= 20)
        for ctl in re.findall(r'<(?:input|select)\b[^>]*>', g):
            check(f"the {name!r} control has a hover hint", bool(attr(ctl, "title")))
    for bid in ("fmore", "reset"):
        b = re.search(r'<button[^>]*\sid="%s"[^>]*>' % bid, bar)
        check(f"the {bid} button has a hover hint", bool(b) and bool(attr(b.group(0), "title")))
    # Chips the page builds itself (the facet chips show their column's values, explained by the label's hint).
    check("each Recruiter has chip gets a hint", "c.title=REC_TIP[k]" in s
          and all(re.search(r"%s:'[^']+'" % k, s) for k in ("Name", "Email", "Phone")))
    check("the Only unseen chip gets a hint", re.search(r"nc\.title='[^']+'", s) is not None)
    # Hovering anywhere over a filter shows its hint (owner, 2026-12-10): the group carries the label's hint, and the label shows a cue.
    check("each filter group carries its label's hint",
          "document.querySelectorAll('#filters .fg').forEach(g=>{const l=g.querySelector('label.f[title]');if(l&&!g.title)g.title=l.title})" in s)
    check("a label with a hint shows it has one (dotted underline, help cursor)",
          ".filters label.f[title]{cursor:help;text-decoration:underline dotted;text-underline-offset:3px}" in s)
    # Option hints where the option's meaning is not obvious: every value the page can show for these filters has one.
    m = re.search(r"const OPT_TIP=(\{.*?\});\n", s, re.S)
    check("the option hints are in one table (OPT_TIP)", bool(m))
    tips = {}
    if m:
        for key, body in re.findall(r"(\w+):\{(.*?)\}", m.group(1)):
            tips[key] = dict(re.findall(r"'([^']+)':'([^']+)'", body))
    want = {"Priority": ["Tier 1", "Tier 2", "Tier 3", "Tier 4", "Tier 5", "Tier 6"],
            "Niche": ["Niche", "Potential", "Not niche", "Unknown"],
            "Skip": ["Not skipped", "Skipped automatically", "Skipped by me"],
            "C2c": ["Verified", "Unverified", "Unknown"], "Rate": ["Verified", "Unverified"],
            "Work": ["Hybrid", "Remote", "Onsite", "Unspecified"], "Flag": ["Has flags", "None"],
            "Resume": ["Has resume path", "No resume path"],
            "Fit": ["Your industry", "No industry needed", "Another industry preferred", "Needs another industry"],
            "Need": ["Required", "Preferred", "Not required", "None"]}
    for key, values in want.items():
        for v in values:
            check(f"the {key} option {v!r} has a hint", len(tips.get(key, {}).get(v, "")) >= 15)
    check("the facet chips take their hint from OPT_TIP (never an empty title, which would hide the group's hint)",
          s.count("const t=(OPT_TIP[k]||{})[v];if(t)c.title=t;") == 1
          and s.count("const t=OPT_TIP.Fit[v];if(t)c.title=t;") == 1 and s.count("const t=OPT_TIP.Need[v];if(t)c.title=t;") == 1)


if __name__ == "__main__":
    main()
    if FAIL:
        print(f"\n{len(FAIL)} check(s) failed")
        sys.exit(1)
    print("\nall tests passed")
