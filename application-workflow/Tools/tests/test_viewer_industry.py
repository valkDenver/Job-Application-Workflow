"""The tracker viewer's industry controls (industry tags, design section 8): the Industries dropdown, the Industry fit chips and the
Industry need chips. The page is one HTML file that works three ways (a workbook opened in the browser, the local helper
tracker_server.py, the portal), so these checks read the page itself.

Three layers:
  1. static checks of the page text (always);
  2. the page's own fit rules (indEntries, needCat, fitCat, indBadge) run on a table of made-up cells, with Node when it is installed,
     else in Chrome or Edge without a window (headless); with neither, only the static checks run and the test says so;
  3. with Chrome or Edge: the whole page loaded with made-up jobs, to check what a candidate does (pick, untick every fit chip, an
     auto-refresh, a reload, Reset, Clear, a tracker without the columns). localStorage is carried from one page load to the next by
     this test, so nothing depends on the browser keeping it.
Made-up data only; temporary files only.

  python Tools/tests/test_viewer_industry.py      prints "all tests passed"
"""
import html, json, os, pathlib, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(os.path.dirname(HERE), "Job Tracker Viewer.html")
FAIL = []

# The industry list of the publisher (publisher/Tools/industries.json, design section 6), in its order. The viewer has the same names
# built in (IND_LIST), so a candidate can pick an industry no loaded job has yet. When the list changes, update all three together:
# publisher/Tools/industries.json, IND_LIST in Job Tracker Viewer.html, and this copy.
INDUSTRIES_26 = [
    "Banking & Financial Services", "Healthcare (Provider / EHR)", "Health Insurance / Payer", "Insurance (P&C / Life)",
    "Government / Public Sector", "Manufacturing", "Semiconductor", "Pharma / Biotech / Life Sciences", "Medical Devices / MedTech",
    "Retail / E-commerce", "Consumer Goods / CPG", "Automotive", "Aerospace & Defense", "Technology / SaaS", "Oil & Gas",
    "Utilities / Energy", "Transportation & Logistics", "Travel & Hospitality", "Higher Education / Education",
    "Advertising & Marketing", "Telecom", "Media & Entertainment", "Real Estate & Construction", "Legal", "Nonprofit", "Agriculture",
]
FITS = ["Your industry", "No industry needed", "Another industry preferred", "Needs another industry"]
FIT_DEF = FITS[:3]
NEEDS = ["Required", "Preferred", "Not required", "None"]
NEED_TIP = ("How strongly the posting asks for an industry. Required: experience in it is needed. Preferred: a plus, not needed. "
            "Not required: the posting names an industry (often the client's) but does not need experience in it. "
            "None: the posting names no industry.")
BANK, HEALTH, GOV, INS = "Banking & Financial Services", "Healthcare (Provider / EHR)", "Government / Public Sector", "Insurance (P&C / Life)"
RETAIL, PHARMA = "Retail / E-commerce", "Pharma / Biotech / Life Sciences"

# (Industry cell or None for a row without the column, Industry Need cell or None, the candidate's industries,
#  expected fit, expected need chip, expected card badge [class, text] or None)
FIT_TABLE = [
    (BANK, "Required", [BANK], "Your industry", "Required", ["badge ind ok", "✓ Banking & Financial Services · required"]),
    (BANK, "Required", [HEALTH], "Needs another industry", "Required", ["badge ind bad", "⚠ Needs Banking & Financial Services"]),
    (f"{BANK}; {INS}; {HEALTH}", "Required", [HEALTH], "Your industry", "Required",
     ["badge ind ok", "✓ Banking & Financial Services, Insurance +1 · required"]),
    (f"{BANK}; {INS}; {HEALTH}", "Required", ["Legal"], "Needs another industry", "Required",
     ["badge ind bad", "⚠ Needs Banking & Financial Services or Insurance +1"]),
    (f"{HEALTH}; {GOV} (Preferred)", "Required", [GOV], "Needs another industry", "Required", ["badge ind bad", "⚠ Needs Healthcare"]),
    (f"{HEALTH}; {GOV} (Preferred)", "Required", [HEALTH], "Your industry", "Required", ["badge ind ok", "✓ Healthcare · required"]),
    (RETAIL, "Not required", [BANK], "No industry needed", "Not required", ["badge ind", "Retail · not required"]),
    (RETAIL, "Not required", [RETAIL], "Your industry", "Not required", ["badge ind ok", "✓ Retail · not required"]),
    (PHARMA, "Preferred", [BANK], "Another industry preferred", "Preferred", ["badge ind", "Pharma · preferred"]),
    (PHARMA, "Preferred", [PHARMA], "Your industry", "Preferred", ["badge ind ok", "✓ Pharma · preferred"]),
    (f"{BANK}; Telecom (Not required)", "Preferred", ["Telecom"], "Your industry", "Preferred",
     ["badge ind ok", "✓ Banking & Financial Services · preferred"]),
    (f"{BANK}; Telecom (Not required)", "Preferred", ["Legal"], "Another industry preferred", "Preferred",
     ["badge ind", "Banking & Financial Services · preferred"]),
    ("Mining", "Required", ["Mining"], "Your industry", "Required", ["badge ind ok", "✓ Mining · required"]),
    ("", "None", [BANK], "No industry needed", "None", None),
    ("", "Not read", [BANK], "No industry needed", "None", None),
    ("", "", [BANK], "No industry needed", "None", None),
    (None, None, [BANK], "No industry needed", "None", None),
    (BANK, "Required", [], "Needs another industry", "Required", ["badge ind", "Banking & Financial Services · required"]),
    (RETAIL, "Not required", [], "No industry needed", "Not required", ["badge ind", "Retail · not required"]),
    # a filled Industry cell whose Industry Need is empty, None, Not read, unknown or missing: open to everyone, like needCat's None
    # (design 5.2: the viewer treats empty, None and Not read the same); the badge names the industry without a level
    (BANK, "", [HEALTH], "No industry needed", "None", ["badge ind", "Banking & Financial Services"]),
    (BANK, "None", [HEALTH], "No industry needed", "None", ["badge ind", "Banking & Financial Services"]),
    (BANK, "Not read", [HEALTH], "No industry needed", "None", ["badge ind", "Banking & Financial Services"]),
    (BANK, "Something else", [HEALTH], "No industry needed", "None", ["badge ind", "Banking & Financial Services"]),
    (BANK, None, [HEALTH], "No industry needed", "None", ["badge ind", "Banking & Financial Services"]),
    (BANK, "", [BANK], "Your industry", "None", ["badge ind ok", "✓ Banking & Financial Services"]),
    (BANK, "Not read", [], "No industry needed", "None", ["badge ind", "Banking & Financial Services"]),
    (f"{BANK}; {GOV} (Preferred)", "", [HEALTH], "Another industry preferred", "None", ["badge ind", "Banking & Financial Services"]),
]


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:600] if detail else ""))


def page_code():
    s = open(PAGE, encoding="utf-8").read()
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", s, re.S)
    return s, scripts[-1] if scripts else ""


def fn_body(code, start):
    """The text of a one-statement definition from `start` to its matching closing brace (the page's functions are on few lines)."""
    i = code.find(start)
    if i < 0:
        return ""
    j, depth = code.index("{", i), 0
    for k in range(j, len(code)):
        depth += {"{": 1, "}": -1}.get(code[k], 0)
        if depth == 0:
            return code[i:k + 1]
    return code[i:]


def pure_block(code):
    """The page's pure industry rules: from the fit names to the facet table (indEntries, needCat, fitCat, shortInd, indBadge)."""
    i, j = code.find("const FIT_M="), code.find("const facets=")
    return code[i:j] if 0 <= i < j else ""


# ---------------------------------------------------------------- 1. static checks

def test_static(s, code):
    for i in ("gInd", "indBtn", "indBtnV", "indPanel", "indQ", "indList", "indClear", "indDone", "gFit", "fFit", "fitNote", "gNeed", "fNeed"):
        check(f"the element #{i} exists once", s.count(f'id="{i}"') == 1, s.count(f'id="{i}"'))
    check("the dropdown is labelled Industries and its button says Pick your industries",
          '>Industries</label><button type="button" class="ddb" id="indBtn"><span class="v" id="indBtnV">Pick your industries</span>' in s)
    check("the panel's wording (approved prototype)",
          "<p>Tick the industries you have experience in. Jobs that require another industry can then be hidden.</p>" in s
          and 'placeholder="Find an industry"' in s and ">Clear</button>" in s and ">Done</button>" in s)
    c2c, ind, fit, rate = (s.find(x) for x in ('id="fC2c"', 'id="gInd"', 'id="gFit"', 'id="fRate"'))
    check("Industries and Industry fit come right after C2C (before Rate)", 0 < c2c < ind < fit < rate, (c2c, ind, fit, rate))
    need, work = s.find('<div class="fg more" id="gNeed">'), s.find('<div class="fg more"><label class="f">Work arrangement</label>')
    check("Industry need is under More, right before Work arrangement (as in the approved prototype)",
          0 < need < work and s.find('<div class="fg', need + 1) == work, (need, work))
    check("the Industry need label's tooltip explains the four values (design 8.4)", f'title="{NEED_TIP}">Industry need</label>' in s)
    check("no inline event handler attributes (the portal's script policy forbids them)", not re.search(r"<[^>]+\son[a-z]+=", s))
    check("the fit chips are in the fixed order", "const FITS=[FIT_M,FIT_O,FIT_P,FIT_X],FIT_DEF=[FIT_M,FIT_O,FIT_P];" in code
          and "const FIT_M='Your industry',FIT_O='No industry needed',FIT_P='Another industry preferred',FIT_X='Needs another industry';" in code)
    check("the fit chips are drawn from FITS (not sorted, all four always)", "FITS.forEach(v=>" in fn_body(code, "function rebuildFit("))
    check("the need chips are in the fixed order", "const NEEDS=['Required','Preferred','Not required','None'];" in code)
    check("all four need chips are always drawn, from NEEDS (design 8.4)", "NEEDS.forEach(v=>" in fn_body(code, "function rebuildNeed(")
          and "if(k==='Need'){rebuildNeed();continue}" in code)
    check("the need ticks are saved by name and kept while a tracker without the column is shown",
          "if(hasInd)needKeep=[...state.Need];" in fn_body(code, "function saveFilters(") and "o.sets.Need=needKeep" in fn_body(code, "function saveFilters("))
    check("the need ticks are restored by name, not from chips that exist", "needKeep=" in fn_body(code, "function restoreFilters(")
          and "k!=='Fit'&&k!=='Need'" in fn_body(code, "function restoreFilters(") and "state.Need=new Set(hasInd?needKeep:[])" in fn_body(code, "function syncNeed("))
    m = re.search(r"const IND_LIST=(\[[^\]]*\]);", code)
    names = json.loads(m.group(1)) if m else None
    check("the built-in industry list is the publisher's 26 names (update INDUSTRIES_26 here, IND_LIST and industries.json together)",
          names == INDUSTRIES_26, names)
    check("the dropdown lists the built-in names, any other name in the loaded jobs and the candidate's own",
          "IND_LIST.forEach(n=>m.set(n,0))" in fn_body(code, "function indCounts(") and "myInd.forEach(" in fn_body(code, "function indCounts("))
    save = fn_body(code, "function saveFilters(")
    check("myIndustries is never written by saveFilters", save and "myInd" not in save and "IKEY" not in save and "myIndustries" not in save, save)
    check("myIndustries is written in one place only (saveInd)", code.count("localStorage.setItem(IKEY,") == 1
          and "localStorage.setItem(IKEY," in fn_body(code, "function saveInd(") and code.count("'myIndustries'") == 1)
    check("the Industry fit ticks and the fit chosen marker are saved with the filters", "o.fitChosen=fitChosen" in save and "o.sets.Fit=" in save, save)
    rest = fn_body(code, "function restoreFilters(")
    check("restore reads the fit chosen marker and the saved fit ticks by name (not from chips that exist)",
          "fitChosen=o.fitChosen===true" in rest and "fitKeep=" in rest and "k!=='Fit'" in rest, rest)
    sync = fn_body(code, "function syncFit(")
    check("the default fit ticks are applied only when no fit chosen marker is saved", "if(!fitChosen){fitKeep=[...FIT_DEF];fitChosen=true}" in sync, sync)
    check("restore applies the fit ticks before the chips are drawn", sync.find("state.Fit=new Set(fitKeep)") < sync.find("rebuildFit()") != -1, sync)
    reset = fn_body(code, "$('reset').onclick=")
    check("Reset keeps myIndustries", reset and "myInd" not in reset.replace("fitLive()", "") and "IKEY" not in reset, reset)
    check("Reset applies the default fit ticks directly (no timer)", "setTimeout" not in reset and "fitDefault()" in reset, reset)
    check("every industry control is hidden when the tracker has no Industry column",
          "hasInd=fields.includes('Industry');['gInd','gFit','gNeed'].forEach(i=>$(i).hidden=!hasInd);" in code)
    check("the fit filter only applies while the tracker has the column and industries are picked",
          "const fitLive=()=>hasInd&&myInd.size>0;" in code)
    check("Industry need counts as a More filter", "const moreActive=()=>state.Work.size+state.Resume.size+state.Need.size;" in code)
    check("Industry and Industry Need follow Visa in the Overview group", "'C2C Status','Visa','Industry','Industry Need','Seniority'" in code)
    check("the card badge uses the page's own indBadge", "const ib=indBadge(j);if(ib)" in code)
    blk = pure_block(code)
    check("the fit rules (design 8.3) are in the page as specified",
          "if(req.length)return req.some(x=>myInd.has(x.n))?FIT_M:FIT_X;return e.some(x=>myInd.has(x.n))?FIT_M:e.some(x=>x.l==='Preferred')?FIT_P:FIT_O" in blk
          and "/^(Required|Preferred|Not required)$/.test(v)?v:'None'" in blk and "(Preferred|Not required)" in blk, blk[:300])
    check("only Required, Preferred and Not required are levels; an empty or other Industry Need is never read as Required",
          "'Required'}" not in blk and "top||" not in blk, blk[:300])


# ---------------------------------------------------------------- 2. the fit rules on made-up cells

PURE_JS = r"""
let myInd=new Set();
%s
const CASES=%s;const OUT=CASES.map(c=>{myInd=new Set(c[2]);const j={};if(c[0]!==null)j.Industry=c[0];if(c[1]!==null)j['Industry Need']=c[1];
 const b=indBadge(j);return [fitCat(j),needCat(j),b?[b.cls,b.text]:null]});
"""


def find_node():
    return shutil.which("node")


def find_browser():
    for n in ("chrome", "msedge", "google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge"):
        p = shutil.which(n)
        if p:
            return p
    cands = []
    for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                      os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")]
    cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    return next((p for p in cands if os.path.isfile(p)), None)


def run_browser(browser, html_text, d, tag):
    """Loads html_text in the browser without a window and returns what its script put in <pre id="__out"> (JSON)."""
    p = os.path.join(d, f"{tag}.html")
    with open(p, "w", encoding="utf-8") as f:
        f.write(html_text)
    prof = os.path.join(d, "profile-" + tag)
    r = subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
                        f"--user-data-dir={prof}", "--dump-dom", pathlib.Path(p).as_uri()],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    m = re.search(r'<pre id="__out">(.*?)</pre>', r.stdout, re.S)
    if not m:
        raise RuntimeError(f"no result from the browser (exit {r.returncode}): {r.stderr[-300:]}")
    return json.loads(html.unescape(m.group(1)))


def wrap(js):
    """A script that runs js and writes OUT (or the error) into <pre id="__out">."""
    return ("<pre id=\"__out\"></pre><script>(()=>{let res;try{" + js + ";res=OUT}catch(e){res={error:String(e&&e.stack||e)}}"
            "document.getElementById('__out').textContent=JSON.stringify(res)})()</script>")


def fit_results(code, node, browser, d):
    cases = [[c[0], c[1], c[2]] for c in FIT_TABLE]
    js = PURE_JS % (pure_block(code), json.dumps(cases))
    if node:
        p = os.path.join(d, "pure.js")
        with open(p, "w", encoding="utf-8") as f:
            f.write(js + "\nprocess.stdout.write(JSON.stringify(OUT));")
        r = subprocess.run([node, p], capture_output=True, text=True, encoding="utf-8", timeout=60)
        if r.returncode:
            return {"error": r.stderr[-600:]}
        return json.loads(r.stdout)
    return run_browser(browser, "<!doctype html><html><body>" + wrap(js) + "</body></html>", d, "pure")


def test_fit_rules(code, node, browser, d):
    got = fit_results(code, node, browser, d)
    if isinstance(got, dict):
        check("the fit rules ran", False, got.get("error"))
        return
    for c, g in zip(FIT_TABLE, got):
        want = [c[3], c[4], c[5]]
        check(f"fit rules: Industry {c[0]!r}, Need {c[1]!r}, mine {c[2]}", g == want, f"got {g}, want {want}")
    check("every fit case ran", len(got) == len(FIT_TABLE), len(got))


# ---------------------------------------------------------------- 3. the whole page, in a browser

def jobs(with_ind=True):
    rows = [(BANK, "Required"), (f"{HEALTH}; {GOV} (Preferred)", "Required"), (RETAIL, "Not required"), (PHARMA, "Preferred"),
            ("", "None"), ("", ""), ("Mining", "Required"), (f"{BANK}; {INS}; {HEALTH}", "Required")]
    out = []
    for n, (ind, need) in enumerate(rows, 1001):
        j = {"Job ID": f"JOB-{n}", "Priority": "Tier 2", "Job Title": f"Analyst {n}", "Company": f"Client {n}", "Pipeline Status": "REVIEW",
             "Date Found": "2026-12-01", "Recruiter Email": f"r{n}@example.com", "jd": f"Made-up description {n}"}
        if with_ind:
            j.update({"Industry": ind, "Industry Need": need})
        out.append(j)
    return out


PAGE_HELPERS = r"""
const J=x=>JSON.parse(JSON.stringify(x));const IND=J(%s),OLD=J(%s);
const chips=id=>[...document.querySelectorAll('#'+id+' .chip')].map(c=>[c.firstChild.textContent,c.classList.contains('on'),+c.dataset.n]);
const onNames=id=>chips(id).filter(c=>c[1]).map(c=>c[0]);
const list=()=>[...$('indList').children].map(e=>e.classList.contains('sec')?'#'+e.textContent:e.children[1].textContent+'='+e.children[2].textContent);
const tick=n=>{const l=[...document.querySelectorAll('#indList label.it')].find(x=>x.children[1].textContent===n);l.querySelector('input').click()};
const LS=()=>{const o={};for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);o[k]=localStorage.getItem(k)}return o};
const hid=()=>['gInd','gFit','gNeed'].map(i=>$(i).hidden);const R={};
"""

PHASE_A = r"""
loadData('ind.xlsx',J(IND),'s1');
R.hidden=hid();R.note=$('fitNote').textContent;R.fit=chips('fFit');R.need=chips('fNeed').map(c=>c[0]);R.btn=$('indBtnV').textContent;
$('indBtn').click();R.open=!$('indPanel').hidden;R.list=list();
tick('Banking & Financial Services');
R.my1=localStorage.getItem('myIndustries');R.fit1=chips('fFit');R.note1=$('fitNote').textContent;R.btn1=$('indBtnV').textContent;
R.count1=$('count').textContent;$('indDone').click();R.done=$('indPanel').hidden;$('indBtn').click();R.list1=list();
$('indQ').value='health';$('indQ').dispatchEvent(new Event('input'));R.search=list();
document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));R.closed=$('indPanel').hidden;
document.querySelectorAll('#fFit .chip.on').forEach(c=>c.click());R.fit2=chips('fFit');R.saved2=JSON.parse(localStorage.getItem('filters'));
R.badges=[...document.querySelectorAll('#cards .badge.ind')].map(b=>[b.className,b.textContent,b.title]);
loadData('ind.xlsx',J(IND),'s2');R.fit3=onNames('fFit');R.count3=$('count').textContent;
R.store=LS();const OUT=R
"""

PHASE_B = r"""
loadData('ind.xlsx',J(IND),'s1');
R.btn=$('indBtnV').textContent;R.fit=onNames('fFit');
$('indBtn').click();R.list=list();document.body.dispatchEvent(new MouseEvent('mousedown',{bubbles:true}));R.closed=$('indPanel').hidden;
$('reset').click();R.fit_reset=onNames('fFit');R.my_reset=localStorage.getItem('myIndustries');R.btn_reset=$('indBtnV').textContent;
R.saved_reset=JSON.parse(localStorage.getItem('filters'));
['No industry needed','Another industry preferred'].forEach(n=>[...document.querySelectorAll('#fFit .chip')].find(c=>c.firstChild.textContent===n).click());
R.fit_m=onNames('fFit');R.count_m=$('count').textContent;
loadData('old.xlsx',J(OLD),'s3');R.old_hidden=hid();R.old_count=$('count').textContent;
loadData('ind.xlsx',J(IND),'s4');R.back_fit=onNames('fFit');
$('indBtn').click();$('indClear').click();R.clear_my=localStorage.getItem('myIndustries');R.clear_note=$('fitNote').textContent;
R.clear_fit=chips('fFit');R.clear_count=$('count').textContent;R.clear_btn=$('indBtnV').textContent;
tick('Banking & Financial Services');R.repick_fit=onNames('fFit');
const OUT=R
"""

PHASE_D = r"""
const tickNeed=n=>[...document.querySelectorAll('#fNeed .chip')].find(c=>c.firstChild.textContent===n).click();
loadData('ind.xlsx',J(IND),'s1');['Preferred','Not required','None'].forEach(tickNeed);R.on=onNames('fNeed');R.count=$('count').textContent;
const noNR=J(IND).filter(j=>j['Industry Need']!=='Not required');
loadData('ind.xlsx',noNR,'s2');R.chips2=chips('fNeed');R.z2=[...document.querySelectorAll('#fNeed .chip')].map(c=>c.classList.contains('z'));
R.saved2=JSON.parse(localStorage.getItem('filters')).sets.Need;
loadData('old.xlsx',J(OLD),'s3');R.old_hidden=hid();R.old_count=$('count').textContent;R.saved3=JSON.parse(localStorage.getItem('filters')).sets.Need;
loadData('ind.xlsx',J(IND),'s4');R.on4=onNames('fNeed');R.count4=$('count').textContent;
$('reset').click();R.reset=onNames('fNeed');R.saved5=JSON.parse(localStorage.getItem('filters')).sets.Need;
const OUT=R
"""

PHASE_C = r"""
loadData('ind.xlsx',J(IND),'s1');
R.fit=onNames('fFit');R.saved=JSON.parse(localStorage.getItem('filters'));R.note=$('fitNote').textContent;
$('indBtn').click();R.list=list().slice(0,3);const OUT=R
"""


def page_run(s, browser, d, tag, seed, body):
    """The real page with made-up jobs: localStorage set to seed before the page's own script, then body run after it."""
    pre = ("<script>localStorage.clear();const __seed=" + json.dumps(seed) + ";for(const k in __seed)localStorage.setItem(k,__seed[k]);</script>")
    js = PAGE_HELPERS % (json.dumps(jobs()), json.dumps(jobs(False))) + body
    i = s.index("<script>")
    k = s.rindex("</body>")
    return run_browser(browser, s[:i] + pre + s[i:k] + wrap(js) + s[k:], d, tag)


def test_page(s, browser, d):
    a = page_run(s, browser, d, "A", {}, PHASE_A)
    if "error" in a:
        check("page phase A ran", False, a["error"])
        return
    check("A: the controls show for a tracker with the Industry column", a["hidden"] == [False, False, False], a["hidden"])
    check("A: before any pick, one muted hint and no fit chips", a["note"] == "Pick your industries to see which jobs fit." and a["fit"] == [], a)
    check("A: the need chips in the fixed order", a["need"] == NEEDS, a["need"])
    check("A: the button says Pick your industries", a["btn"] == "Pick your industries", a["btn"])
    check("A: the button opens the panel", a["open"])
    lst = a["list"]
    names = [x.rsplit("=", 1)[0] for x in lst if not x.startswith("#")]
    head = ["#All industries in your jobs", f"{BANK}=2", f"{HEALTH}=2", f"{GOV}=1", f"{INS}=1", "Mining=1", f"{PHARMA}=1", f"{RETAIL}=1"]
    check("A: the panel lists the jobs' industries by count first", lst[:len(head)] == head, lst[:10])
    check("A: then every other built-in industry with 0 (a portal candidate on a quiet day can still pick theirs)",
          sorted(names) == sorted(INDUSTRIES_26 + ["Mining"]) and all(x.endswith("=0") for x in lst[len(head):]), lst)
    check("A: a pick is saved under myIndustries at once", json.loads(a["my1"] or "null") == [BANK], a["my1"])
    check("A: the first pick ticks the three default fit chips, in the fixed order with counts",
          a["fit1"] == [[FITS[0], True, 2], [FITS[1], True, 3], [FITS[2], True, 1], [FITS[3], False, 2]], a["fit1"])
    check("A: the note says what is hidden", a["note1"] == "Hiding 2 jobs that require another industry.", a["note1"])
    check("A: the jobs that need another industry are hidden", a["count1"].startswith("6 of 8 jobs"), a["count1"])
    check("A: the button shows the short name", a["btn1"] == BANK, a["btn1"])
    check("A: Done closes the panel", a["done"])
    check("A: reopened, the candidate's industries come first in the panel", a["list1"][:3] == ["#Your industries", f"{BANK}=2", "#All industries in your jobs"],
          a["list1"][:4])
    check("A: Find an industry filters the list", a["search"] == ["#Matches", f"{HEALTH}=2", "Health Insurance / Payer=0"], a["search"])
    check("A: Escape closes the panel", a["closed"])
    check("A: unticking every fit chip shows every job and is saved with the fit chosen marker",
          [c[1] for c in a["fit2"]] == [False] * 4 and a["saved2"].get("fitChosen") is True and a["saved2"]["sets"].get("Fit") == [], a["saved2"])
    want_badges = [["badge ind ok", "✓ Banking & Financial Services · required"], ["badge ind bad", "⚠ Needs Healthcare"],
                   ["badge ind", "Retail · not required"], ["badge ind", "Pharma · preferred"], ["badge ind bad", "⚠ Needs Mining"],
                   ["badge ind ok", "✓ Banking & Financial Services, Insurance +1 · required"]]
    check("A: one industry badge per job that names an industry (design 8.1)", [b[:2] for b in a["badges"]] == want_badges, a["badges"])
    check("A: the badge's tooltip has both cells", a["badges"] and a["badges"][1][2] == f"Industry: {HEALTH}; {GOV} (Preferred)\nIndustry Need: Required",
          a["badges"][:2])
    check("A: an auto-refresh keeps every fit chip unticked", a["fit3"] == [] and a["count3"].startswith("8 of 8 jobs"), (a["fit3"], a["count3"]))

    seed = dict(a["store"])
    seed["myIndustries"] = json.dumps([BANK, "Old Name"])
    b = page_run(s, browser, d, "B", seed, PHASE_B)
    if "error" in b:
        check("page phase B ran", False, b["error"])
        return
    check("B: a reload restores the industries", b["btn"] == "Banking & Financial Services, Old Name", b["btn"])
    check("B: a reload keeps every fit chip unticked (the fit chosen marker)", b["fit"] == [], b["fit"])
    check("B: a picked industry on no list still shows under Your industries with 0",
          b["list"][:4] == ["#Your industries", f"{BANK}=2", "Old Name=0", "#All industries in your jobs"], b["list"][:5])
    check("B: a click outside closes the panel", b["closed"])
    check("B: Reset ticks the three default fit chips at once", b["fit_reset"] == FIT_DEF, b["fit_reset"])
    check("B: Reset keeps the industries", json.loads(b["my_reset"] or "null") == [BANK, "Old Name"]
          and b["btn_reset"] == "Banking & Financial Services, Old Name", (b["my_reset"], b["btn_reset"]))
    check("B: Reset's defaults are saved with the marker", b["saved_reset"]["sets"].get("Fit") == FIT_DEF and b["saved_reset"].get("fitChosen") is True,
          b["saved_reset"])
    check("B: Your industry only", b["fit_m"] == ["Your industry"] and b["count_m"].startswith("2 of 8 jobs"), (b["fit_m"], b["count_m"]))
    check("B: a tracker without the Industry column hides the controls and hides no job",
          b["old_hidden"] == [True, True, True] and b["old_count"].startswith("8 of 8 jobs"), (b["old_hidden"], b["old_count"]))
    check("B: back on a tracker with the column, the fit ticks are as they were", b["back_fit"] == ["Your industry"], b["back_fit"])
    check("B: Clear unticks every industry, saves that, shows the hint and hides no job",
          b["clear_my"] == "[]" and b["clear_note"] == "Pick your industries to see which jobs fit." and b["clear_fit"] == []
          and b["clear_count"].startswith("8 of 8 jobs") and b["clear_btn"] == "Pick your industries", b)
    check("B: picking again after Clear brings back the saved fit ticks, not the defaults (marker set)", b["repick_fit"] == ["Your industry"],
          b["repick_fit"])

    c = page_run(s, browser, d, "C", {"filters": json.dumps({"sets": {"Fit": []}}), "myIndustries": json.dumps(["Telecom"])}, PHASE_C)
    if "error" in c:
        check("page phase C ran", False, c["error"])
        return
    check("C: saved filters without the marker get the default fit ticks, and the marker", c["fit"] == FIT_DEF and c["saved"].get("fitChosen") is True,
          c)
    check("C: an industry with no loaded job can be picked (0)", c["list"] == ["#Your industries", "Telecom=0", "#All industries in your jobs"], c["list"])
    dd = page_run(s, browser, d, "D", {}, PHASE_D)
    if "error" in dd:
        check("page phase D ran", False, dd["error"])
        return
    picked = ["Preferred", "Not required", "None"]
    check("D: need ticks filter the jobs", dd["on"] == picked and dd["count"].startswith("4 of 8 jobs"), (dd["on"], dd["count"]))
    check("D: a load without any Not required job keeps all four need chips and the tick (0, zero style)",
          [[c[0], c[1]] for c in dd["chips2"]] == [["Required", False], ["Preferred", True], ["Not required", True], ["None", True]]
          and dd["chips2"][2][2] == 0 and dd["z2"] == [False, False, True, False], (dd["chips2"], dd["z2"]))
    check("D: and the saved need ticks keep it", dd["saved2"] == picked, dd["saved2"])
    check("D: a tracker without the Industry column hides no job and keeps the saved need ticks",
          dd["old_hidden"] == [True, True, True] and dd["old_count"].startswith("8 of 8 jobs") and dd["saved3"] == picked, dd)
    check("D: back on a tracker with the column, the need ticks are as they were", dd["on4"] == picked and dd["count4"].startswith("4 of 8 jobs"),
          (dd["on4"], dd["count4"]))
    check("D: Reset clears the need ticks", dd["reset"] == [] and dd["saved5"] == [], (dd["reset"], dd["saved5"]))

    check("C: the note counts the jobs that require another industry", c["note"] == "Hiding 4 jobs that require another industry.", c["note"])


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # failure details hold characters a Windows console cannot show
    s, code = page_code()
    test_static(s, code)
    node, browser = find_node(), find_browser()
    with tempfile.TemporaryDirectory() as d:
        if node or browser:
            try:
                test_fit_rules(code, node, browser, d)
            except Exception as e:  # noqa: BLE001
                check("the fit rules ran", False, f"{type(e).__name__}: {e}")
        else:
            print("(fit rules checked by pattern only: neither Node nor Chrome/Edge was found)")
        if browser:
            try:
                test_page(s, browser, d)
            except Exception as e:  # noqa: BLE001
                check("the page checks ran", False, f"{type(e).__name__}: {e}")
        else:
            print("(page checks skipped: Chrome or Edge not found)")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
