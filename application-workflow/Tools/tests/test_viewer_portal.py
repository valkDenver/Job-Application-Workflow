"""The tracker viewer's portal mode (migration Phase 3), checked statically: the page is one HTML file that works three ways (a workbook
opened in the browser, the local helper tracker_server.py, and the platform's portal). Portal mode is chosen only by the platform's boot
object (window.TRACKER_API with mode "portal"); the other two modes keep their code paths. The behaviour of all three is checked in a
browser before a release (the portal repository's Phase 3 browser check); this file pins what can be checked without one.

  python Tools/tests/test_viewer_portal.py      prints "all tests passed"
"""
import os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(os.path.dirname(HERE), "Job Tracker Viewer.html")
FAIL = []


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:300] if detail else ""))


def main():
    s = open(PAGE, encoding="utf-8").read()
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", s, re.S)
    code = scripts[-1] if scripts else ""
    check("portal mode is decided in one place, by the boot object's mode",
          len(re.findall(r"const PORTAL=", code)) == 1 and "const PORTAL=!!(API&&API.mode==='portal');" in code)
    check("file mode still reads the workbook's Master Tracker and JD Store",
          "wb.Sheets['Master Tracker']" in code and "wb.Sheets['JD Store']" in code and "function loadFile(" in code)
    check("one shared function shows a loaded tracker in every mode", "function loadData(" in code and "return loadData(file.name," in code)
    for route in ("/api/file", "/api/stat", "/api/edit", "/api/call", "/api/seen"):
        check(f"the helper's route {route} is still used", f"'{route}'" in code)
    for route in ("/api/tracker", "/api/jd", "/api/search", "/api/connect"):
        check(f"portal route {route} is used only in portal code", f"'{route}'" in code)
    check("the helper's token header is sent only when the helper gave a token", "API&&API.token?{'X-Token':API.token}:{}" in code)
    check("a dropped file never replaces the portal's tracker", "&&!PORTAL)loadFile(e.dataTransfer.files[0])" in code)
    check("portal edits carry the job's last change, the helper's the workbook's time",
          "PORTAL?Object.assign({t:(shownJob===payload.job&&shownT)||jobT(payload.job)},payload):Object.assign({mtime:serverMtime},payload)" in code)
    check("a refused portal edit shows the current values", "if(PORTAL&&o.current){" in code and "Changed since you opened it" in code)
    check("descriptions are loaded when a job is opened, in portal mode only", "if(PORTAL&&j.jd===undefined)loadJd(j,pre)" in code)
    check("the portal polls every 30 s at most", "PORTAL&&Date.now()-lastPoll<30000" in code)
    # Phase 4 (D1): the portal opens at today and loads by date; an older Date from fetches from that day, empty fetches everything
    check("test_portal_starts_at_today: the portal's date starts at the browser's local day",
          "let portalFrom=localDay(),portalOldest='',dateT=null;" in code and "const localDay=()=>new Date(Date.now()-new Date().getTimezoneOffset()*6e4).toISOString().slice(0,10);" in code)
    check("test_portal_starts_at_today: a saved Date from is never restored in portal mode (other filters are)",
          "if(i==='dDate'&&PORTAL)return;" in code and "if(PORTAL)$('dDate').value=portalFrom;" in code)
    check("test_portal_load_sends_from: every portal load, the periodic one too, sends the portal's date",
          "portalPost('/api/tracker',{from:portalFrom})" in code and "portalPost('/api/tracker',{})" not in code)
    check("test_date_change_reloads: Date from changes reload once the date has settled (0.7 s; typing a date by keyboard fires change"
          " per part and empty in between: final review 2)",
          "$('dDate').addEventListener('change',()=>{if(!PORTAL)return;clearTimeout(dateT);dateT=setTimeout(()=>setPortalFrom($('dDate').value),700)});" in code)
    check("a year before 2000 (half typed) or any malformed date (a 5-digit year) is never loaded (pre-merge review 2)",
          "if(v&&(!/^\\d{4}-\\d{2}-\\d{2}$/.test(v)||v<'2000-01-01'))return;" in code)
    check("a cleared date or one before the portal's oldest day is moved to that day before it is sent (183 days, owner 2026-12-10)",
          "function setPortalFrom(v){" in code and "if(portalOldest&&(!v||v<portalOldest))v=portalOldest;" in code
          and "portalFrom=v;$('dDate').value=v;apiLoad(false)" in code)
    check("the oldest day comes from the platform's answer and limits the date box",
          "if(t.oldest){portalOldest=t.oldest;$('dDate').min=t.oldest}" in code and "let portalFrom=localDay(),portalOldest='',dateT=null;" in code)
    check("the date the platform used is shown (a page opened before the limit, or a clock a day apart)",
          "if((t.from||'')!==portalFrom){portalFrom=t.from||'';$('dDate').value=portalFrom}" in code)
    check("the Date from hint says how far back the portal goes",
          "On the portal, also sets how far back jobs load (at most 6 months; older jobs are kept, just not shown)." in s)
    check("an answer for another date than the one now chosen is dropped (final review 1: a slower, older answer never wins)",
          "const fromFor=(p,o)=>o&&(!p||p<o)?o:(p||'');" in code
          and "const staleList=t=>'from' in t&&(t.from||'')!==fromFor(portalFrom,t.oldest||'');" in code
          and code.count("if(staleList(t))return false;") == 2
          and "if(staleList(t))return false;const ok=loadData(" in code)
    check("a service that does not echo from (older than this page) is never dropped (pre-merge review 4)", "'from' in t&&" in code)
    check("unsaved edits are not dropped by a date change without asking (final review 4)",
          "if(editDirty&&!confirm('You have unsaved changes in the open job. Change the dates shown anyway?')){$('dDate').value=portalFrom;render();return}" in code)
    check("reset in portal mode goes back to today", "if(PORTAL){$('dDate').value=localDay();setPortalFrom(localDay())}" in code)
    check("test_search_hint_names_the_date",
          "'Searching jobs found from '+portalFrom+'; move Date from back for older ones'" in code)
    check("a refused save or call shows the platform's reason (its answers carry 'error'; pre-merge review F3)",
          "toast(o.message||o.error||'Could not save.',true)" in code and "toast(o.message||o.error||'Could not log the call.',true)" in code)
    check("loadData's failure never says 'workbook' in the portal",
          "showErr((PORTAL?'Could not show your tracker: ':'Could not read the workbook: ')+e.message)" in code)
    check("an edit carries the time the job was shown, not one a background reload refreshed (review C1)",
          "shownJob=j['Job ID'];shownT=j._t||loadedAt;" in code and "t:(shownJob===payload.job&&shownT)||jobT(payload.job)" in code)
    check("after a refused edit the next save uses the current values' time", "shownT=o.current._t||shownT;" in code)
    check("portal errors say what to do (reload to sign in again), not 'helper'",
          code.count("PORTAL?'(portal not reachable: reload the page)':'(helper not reachable)'") == 2
          and code.count("PORTAL?'Could not reach the portal (reload the page; you may need to sign in again): ':'Could not reach the viewer helper: '") == 2)
    check("the portal never says 'workbook' about saving", "el('span','',PORTAL?'saves to your tracker':'saves to the workbook')" in code
          and code.count("PORTAL?'Saved ") == 2, code.count("PORTAL?'Saved "))
    check("a search restored after a reload also asks the platform (descriptions are not in the list)",
          "if(ok){serverMtime=t.stamp;loadedAt=t.loaded_at;$('autoNote').textContent='';if($('q').value.trim())portalSearch()}" in code)
    check("the C2C filter has three chips: Verified, Unverified (any other text, never cut short) and Unknown (empty)",
          "const c2cCat=j=>{const s=String(j['C2C Status']||'').trim();return /^verified/i.test(s)?'Verified':s?'Unverified':'Unknown'};" in code
          and "s.slice(0,24)" not in code)
    check("the page names no platform address", not re.search(r"https?://(?!example\.com)[a-z0-9.-]+\.[a-z]{2,}", code.replace("http://www.w3.org", "")),
          re.findall(r"https?://[a-z0-9.-]+\.[a-z]{2,}", code)[:5])
    check("no inline event handler attributes (the portal's script policy forbids them)", not re.search(r"<[^>]+\son[a-z]+=", s))
    check("the button reads Connect my tools and the old key button is gone",
          "b.textContent='Connect my tools'" in code and "Get a key for my tools" not in code and "/api/tool-key" not in code and "function getKey(" not in code)
    check("connect asks GET /api/connect first, then confirms with the exact text only when a key exists",
          "portalGet('/api/connect')" in code and "if(st.has_key&&!confirm('You are already connected on a computer; connecting here stops it working there. Go ahead?'))return;" in code
          and 0 <= code.find("portalGet('/api/connect')") < code.find("portalPost('/api/connect',{})"))
    check("connect copies the setup text and toasts the exact success text",
          "navigator.clipboard.writeText(o.setup)" in code and "toast('Copied. Go back to Claude and say done.')" in code)
    check("cancelling Show it toasts that nothing was copied",
          "toast('Not copied. Click Connect my tools again when you are ready.',true)" in code and "if(confirm('Could not copy it automatically. Show it?'))" in code
          and "else toast('Not copied." in code)
    check("on a clipboard failure the setup text is offered through Show it and prompt()",
          "Show it?'))prompt(" in code and "prompt('Your setup text. Copy all of it, then go back to Claude and say done:',o.setup)" in code)
    check("the setup text never reaches the DOM or the log",
          not re.search(r"(textContent|innerHTML|innerText|value)\s*=[^=;]*setup", code) and not re.search(r"console\.\w+\([^)]*setup", code)
          and not re.search(r"toast\([^)]*o\.setup", code))
    check("a refused connect (for example 503) shows the server's message as is",
          "toast(e.message,true)" in code and "async function portalGet(" in code)
    check("connect cannot run twice at once: a busy flag from the click until the call settles, cleared in a finally",
          "let connectBusy=false;" in code and "if(connectBusy)return;connectBusy=true;" in code and "finally{connectBusy=false}" in code)
    check("a response without the setup text copies nothing and shows an error",
          "if(typeof o.setup!=='string'||!o.setup.startsWith('candidate-platform-setup:')){toast('The portal did not return the setup text. Try again.',true);return}" in code
          and 0 <= code.find("o.setup.startsWith(") < code.find("navigator.clipboard.writeText(o.setup)"))
    check("without the bar, portal mode links to Marketing profile, built next to the Exclusions button",
          "x.id='exclBtn'" in code and "id='profileLink'" in code.replace('"', "'") and "'/portal/profile'" in code
          and code.find("profileLink") > code.find("x.id='exclBtn'") >= 0)
    check("the link is made only in portal code", len(re.findall(r"/portal/profile", s)) == 1)
    check("that link opens in a new tab (under the bar the portal's menu has the link, and the page asks before leaving)",
          "p.href='/portal/profile';p.target='_blank';p.rel='noopener';" in code)
    check("the bar is used only when the portal sent nav and the page has the bar's two slots",
          "const NAV=PORTAL&&API.nav&&$('barTools')&&$('barMenu')?API.nav:null;" in code)
    check("the page height follows the bar's height; 49px stays the default for every other mode",
          s.count("calc(100vh - var(--head,49px))") == 2 and "calc(100vh - 49px)" not in s
          and "document.documentElement.style.setProperty('--head',(NAV.height||52)+'px')" in code)
    check("with the bar the viewer's own header is hidden, and hidden wins over its display:flex",
          "header[hidden]{display:none}" in s and "document.querySelector('header').hidden=true" in code)
    check("Filters and Reload move into the bar's tools slot; the Auto-refresh checkbox does not",
          "$('barTools').append($('ftoggle'),$('reload'))" in code and "$('autoL'))" not in code)
    check("Connect my tools and Exclusions go just before the portal's Sign out, wherever the tools slot is",
          "$('barSignout').before(b,x)" in code and "lastElementChild" not in code)
    check("the buttons are in the bar before the viewer's header is hidden",
          0 <= code.find("$('barTools').append($('ftoggle'),$('reload'))") < code.find("document.querySelector('header').hidden=true")
          and 0 <= code.find("$('barSignout').before(b,x)") < code.find("document.querySelector('header').hidden=true"))
    check("the profile link is made only without the bar, and reads Marketing profile",
          "if(!NAV){const p=document.createElement('a');p.id='profileLink';" in code and "p.textContent='Marketing profile'" in code
          and "My profile" not in s)
    check("under the bar there is no Auto-refresh checkbox, and a stored 'off' is ignored",
          "try{autoOn=!!NAV||localStorage.getItem('autoRefresh')!=='off'}catch{}" in code and "$('autoL').hidden=!!NAV" in code
          and "$('autoL').hidden=false" not in code)
    check("the other modes keep the checkbox and its stored choice",
          "$('auto').onchange=()=>{autoOn=$('auto').checked;" in code and "localStorage.setItem('autoRefresh',autoOn?'on':'off')" in code)
    check("polling is still every 30 s at most, while visible", "PORTAL&&Date.now()-lastPoll<30000" in code and "||document.hidden)return;" in code)
    check("a failed poll or load shows a note in the bar: access changed for 401/403, unreachable otherwise; the next good one clears it",
          "const UNREACHABLE=\"Can't reach the portal. Reload the page\",DENIED='Your access changed. Reload the page';" in code
          and "const barNote=t=>{if(!NAV)return;$('barNote').textContent=t;$('barNote').hidden=!t};" in code
          and code.count("barNote(e.status===401||e.status===403?DENIED:UNREACHABLE)") == 2 and code.count("barNote('')") >= 2
          and "n.id='barNote'" in code and code.count("e.status=r.status") >= 2)
    check("Reload's tooltip is the source text and the last update time",
          "const barTip=()=>{if(NAV)$('reload').title=$('src').textContent+' \\u00b7 checked '+new Date().toLocaleTimeString()};" in code
          and code.count("barTip()") >= 3)
    check("Review Focus 1: leaving the page with unsaved edits asks first, in every mode",
          "window.addEventListener('beforeunload',e=>{if(editDirty){e.preventDefault();e.returnValue=''}})" in code)
    check("the skip link's target is the viewer's one main element, unchanged", len(re.findall(r"<main\b", s)) == 1
          and '<main id="app"' in s and s.count('id="app"') == 1 and 'id="main"' not in s)
    check("the note is a status region, hidden until there is something to say, and is the tools slot's last child",
          "n.setAttribute('role','status');n.hidden=true;$('barTools').append(n);" in code
          and 0 <= code.find("$('barTools').append($('ftoggle'),$('reload'))") < code.find("$('barTools').append(n);"))
    check("without the bar the two buttons stay in the viewer's header, after Reload",
          "else{$('reload').after(b);b.after(x)}" in code)
    check("the Exclusions panel is placed against the portal's account button while its own button sits in the closed menu",
          "const a=(NAV&&$('barMenu').hidden&&$('barAccount'))||$('exclBtn'),r=a.getBoundingClientRect();" in code)
    check("a bar without Sign out or the account button does not stop the page: the two buttons go to the menu's end, the panel to its own button",
          "if($('barSignout'))$('barSignout').before(b,x);else $('barMenu').append(b,x);" in code
          and 0 <= code.find("else $('barMenu').append(b,x);") < code.find("document.querySelector('header').hidden=true")
          and "||$('exclBtn'),r=a.getBoundingClientRect();" in code)
    check("when a load leaves no job open, there are no unsaved edits left to ask about (no Leave site? on a bar tab or Sign out)",
          "else{editDirty=false;$('detail').replaceChildren(el('div','empty','Select a job to see its details and full description.'))}" in code)
    check("a recruiter's email or phone link opens outside this page, so a click with unsaved edits never asks Leave site?"
          " (and a web mail handler cannot replace the viewer)",
          "a.href=(isMail?'mailto:':'tel:')+(isMail?m[0]:m[0].replace(/[^\\d+]/g,''));a.target='_blank';a.rel='noopener';" in code
          and code.count("'mailto:'") == 1 and code.count("'tel:'") == 1)
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
