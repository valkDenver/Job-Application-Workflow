# Job Application Workflow: candidate guide

For people and for AI assistants. Read this file first.

**Where to run it: Claude Code**, in the Claude desktop app's Code tab (or the `claude` command line), opened in this `application-workflow` folder. It runs the workflow's checks and scripts on your computer, saves your resumes in the standard folders and updates your tracker on your portal. Chat apps (Claude Projects, ChatGPT, Custom GPTs) are limited: see [Chat apps (limited)](#chat-apps-limited).

Three prompts work in sequence on your tracker, which lives on your online portal (the address is in the welcome message from the person who onboarded you). New jobs arrive there on their own from the job search someone else runs:

| Step | What | File |
|---|---|---|
| Setup (once) | Check the computer, connect your tools to your portal | `0 - Setup.txt` |
| Profile | Build or update your Candidate Profile, from your resume or by answering questions | `0b - Profile.txt` |
| Jobs | New jobs arrive in your portal on their own after each search run | your portal (see [Your jobs](#your-jobs)) |
| Module 02 | Vendor call | `2 - Vendor Call Assistant.txt` |
| Module 03 | Resume | `3 - Resume Generator.txt` |
| Module 04 | Recruiter email and follow-ups | `4 - Recruiter Follow-up Email.txt` |

There is no Module 01 here: the job search is run by the person who onboarded you. Nothing is sent or applied to automatically; you review and send everything. (Optional: to apply to Dice jobs automatically in rounds you approve, see [`../dice-auto-apply/README.md`](../dice-auto-apply/README.md).)

## Quick path

You need the welcome message from the person who onboarded you: it has your portal's address, and your email is already on its sign-in list.

1. **Git.** Windows: install Git for Windows from [git-scm.com/download/win](https://git-scm.com/download/win) (the default options are fine). Mac: open Terminal (Cmd+Space, type Terminal), type `git --version` and accept the offer to install the Command Line Tools. Git fetches this folder and keeps it up to date ([Getting updates](#getting-updates)).
2. **Python 3.9 or later** from [python.org](https://www.python.org). On Windows, if the installer shows an "Add python.exe to PATH" box, tick it.
3. **Claude.** Install the Claude desktop app ([claude.ai/download](https://claude.ai/download)) and sign in. Its **Code** tab (Claude Code), which you use for everything below, needs a paid plan that includes Claude Code (Pro or Max for individuals; Team and Enterprise seats include it too). If the app was already open while you installed Git or Python, quit it completely (on Windows also from the icons by the clock) and open it again, so it finds them.
4. **This folder.** Open a new terminal (Windows: Start menu, type PowerShell; Mac: Cmd+Space, type Terminal). It starts in your home folder. Run:
   ```
   git clone https://github.com/valkDenver/Job-Application-Workflow.git
   ```
   It makes a `Job-Application-Workflow` folder in your home folder (Windows: `C:\Users\<you>`; Mac: `/Users/<you>`). Use no other copy of the workflow. (Without git you can use **Code > Download ZIP** on the GitHub page and unzip it, but that copy never updates itself: see [Getting updates](#getting-updates).)
5. **Open it in Claude.** In the Code tab, open the `application-workflow` folder inside `Job-Application-Workflow` (not the outer folder). If Claude Code asks whether you trust the folder, say yes: its update check is part of the folder's settings.
6. **Type `/setup`** (or say "Set up the workflow. Follow 0 - Setup.txt."). It goes one step at a time and waits for you where it needs you:
   1. checks your computer (`Tools/setup_check.py`) and shows what is OK and what to fix;
   2. installs the two Python packages, after your OK;
   3. tells you whether Microsoft Word (Windows) or LibreOffice (Mac) is there to fit resumes to three pages (optional);
   4. offers to build your Candidate Profile now or later (it is needed before your first resume or email);
   5. connects your tools to your portal (`/connect`, see [Connecting your tools](#connecting-your-tools-connect)): you sign in to the portal, click your name at the top right, choose **Connect my tools** and say "done";
   6. checks Gmail (optional: Module 04 uses it to create drafts);
   7. runs the check once more. Setup is done when its tracker line says you are on your portal; a Word or LibreOffice line and a profile you chose to build later may still say FIX; Claude helps you with anything else that says FIX.

   Run `python Tools/setup_check.py` (Mac: `python3`; Windows: `py` if `python` is not found) any time something seems wrong.

Then use the commands in [How to run](#how-to-run) (for example `/call-prep JOB-1014`, then `/build-resume JOB-1014`) in the Code tab: no pasting prompts or attaching files. Every `Tools/...` command in this guide runs from the `application-workflow` folder, and Claude Code runs them for you.

Never share your profile or a downloaded copy of your tracker; they contain personal data. Your profile is stored on your portal; the file in this folder is a download of it.

### What the setup does (to do it by hand)

1. Packages (Python 3.9 or later): `pip install -r requirements.txt` (Mac: `python3 -m pip install --user -r requirements.txt`). For resumes fitted to exactly three pages you also need Microsoft Word (Windows) or LibreOffice (Mac); without it resumes are still saved at the template's normal size.
2. Tracker: it is on your portal, made for you by the person who onboarded you. Type **`/connect`** to connect your tools to it ([Connecting your tools](#connecting-your-tools-connect)). Your resumes stay on your computer.
3. Profile: say **"Build my profile"** (it follows `0b - Profile.txt`): it fills the profile from your current resume if you have one, or asks you section by section, drafts each employer's Domain guidance and Seniority notes for you to confirm, and writes the file only after your yes. Later, `/check-setup` brings it up to date when the template changes and asks for anything missing or out of date. By hand: edit it on the **Marketing profile** page of your portal (in the menu under your name, top right), or ask Claude to change it. Do not edit the file in this folder: it is a download, and the next pull replaces it (an edit made there is kept in `Profile backups`).
   - **For your first resume or email** you need only the top part: personal details, your employers (most recent first, dates like `Jan 2020 - Mar 2023` or `Jan 2025 - Present`, unused employer blocks left empty) and the resume layout. Check it with `python Tools/profile_check.py`.
   - **Before your first vendor call**, fill in the Vendor Call Facts on the Marketing profile page of your portal, or with Claude (`/check-setup`) (background and study overlap, authorization, rate, availability, standard answers, references; the employer of record comes filled in). Write N/A for anything that does not apply to you and leave a field blank only if it is truly unknown, then set "Facts last confirmed on". `python Tools/profile_check.py --level call` lists what is still blank or out of date, and Module 02 runs it before each call.
4. Gmail: connect it in Claude (Customize > Connectors); Module 04 uses it to create drafts and check your sent mail, never to send. Without it, Module 04 shows the email text to paste.
5. Jobs: nothing to do; they arrive in your portal on their own ([Your jobs](#your-jobs)).

## Getting updates

A copy cloned as in [Quick path](#quick-path) step 4 follows the `main` branch and updates itself. Each time you start a new session in Claude Code in this folder, `Tools/self_update.py` looks for the latest version and moves your copy forward to it. It only moves forward: it never changes back or replaces a file you changed, and it never touches your own files (your portal connection, your Candidate Profile, your resumes). The first time you open the folder, Claude Code may ask whether you trust it; say yes (the update check is part of this folder's settings). Continuing an earlier session does not check again.

The check gives Claude one line, and Claude tells you when it matters. `python Tools/setup_check.py` (Mac: `python3`) shows the state at any time on its `workflow updates:` line.

| The line | What it means |
|---|---|
| `Workflow up to date (<version>).` | You have the latest version. Nothing to do |
| `Workflow updated from <old> to <new> (N change(s); latest: ...).` | Your copy moved to the latest version. Nothing to do |
| `Workflow updates are off: this copy is not a git clone (README, Getting updates).` | You have a ZIP copy. It works, but it does not update itself: see below |
| `Workflow update waiting: you changed <files>. Type /check-setup.` | A file of the workflow was changed on your computer, so a new version is not installed and your change is kept. Ask the person who onboarded you; updates start again when the file is back as it came |
| `Workflow updates paused: this copy and the latest version have gone different ways. Ask the person who onboarded you.` | Your copy cannot move forward to the latest version. Nothing was changed; ask the person who onboarded you |
| `Could not check for workflow updates (<reason>); working on <version>.` | No internet, or no answer in 15 seconds. You go on working with the version you have; the next session checks again |
| `Workflow update not applied: git refused it; working on <version>. ...` | Usually a file from this folder is open (close it and start a new session), or one of your own files is where the update adds one. Nothing was changed; if it happens again, ask the person who onboarded you |

**A copy you cloned earlier** (it follows `main`): run `git pull` once in the repository folder (the one that holds `application-workflow`). From the next session on, updates arrive by themselves. A copy that was moved to the old `release` branch is left alone (its `workflow updates:` line says `off (branch release: ...)`): ask the person who onboarded you to move it back to `main`.

**A ZIP copy** does not update itself. Download it again and type `/connect` again (your profile comes from your portal, and your resumes are in `Documents/Job Application Workflow/Resumes`, outside this folder, so nothing needs moving); or clone the repository as in Quick path step 4 and do the same once, and updates then arrive by themselves.

## Your jobs

New jobs arrive in your portal on their own after each search run; there is nothing to import. Work them in your portal: set your own Pipeline Status, dates and notes there, or let the modules do it. Feed Job IDs start at JOB-1001 and go up, with gaps (those jobs went to other candidates' feeds).

Good to know:
- New jobs are added after each search run, on weekdays: the runs start at about 9:10, 12:10 and 17:05 Mountain time, and their new jobs are usually in your portal by about 10:00, 13:00 and 18:00, sometimes later. Each run adds the jobs posted since the previous one; Monday morning's run also adds the weekend's jobs.
- The search only ever adds jobs. If a job closes or a recruiter email is added later, your portal does not show it. Check the job link before you spend time on it.
- If something looks wrong in a job, tell the person who onboarded you.
- What the search looks for: contract jobs posted in the last 24 hours, up to Senior level, niche technologies first, pay of $55/hr or more (a job whose stated hourly maximum is below $55 is excluded). Excluded: W2-only, no C2C, US-citizen or green-card or clearance-only, full-time or permanent only, Canada or outside the U.S., Architect/Lead/Manager levels, AI-training gig listings, postings no longer accepting applications, more than 13 years of experience, face-to-face interviews. Workday, Software Engineer, AI/ML, Java and front or back end roles are also kept when the hourly rate is $55 or more and C2C is not ruled out (they rank last).
- The Priority column shows the tier (Tier 1 is best). Jobs from 30 Nov 2026 on are tiered by what lets you act: Tier 1 = C2C verified and a recruiter email or phone; Tier 2 = a recruiter email or phone, C2C still to confirm with the recruiter; Tier 3 = C2C verified and a rate, no contact; Tier 4 and 5 = C2C verified, no contact and no rate (Tier 4 niche, Tier 5 not confirmed niche); Tier 6 = neither C2C nor a contact. Inside a tier, jobs with a phone come first. Older jobs keep the tier they arrived with (then Tier 4 or 5 meant the rate or C2C was unverified). The Tier Reason column says what is missing.

## How to run

### Commands

Type these in Claude Code's Code tab, opened in this folder (type `/` to see them all). They find your tracker (your portal) and Candidate Profile themselves; you never type a file name. A plain sentence works too ("draft the email for JOB-1234"): Claude picks the matching command.

| Command | What it does |
|---|---|
| `/setup` | One-time guided setup: checks this computer, your profile, connects your tools to your portal, Gmail |
| `/connect` | Connect this computer's tools to your portal (also on a new computer); say "disconnect" for a computer you stop using |
| `/profile` | Build your Candidate Profile the first time, from your resume or by answering questions |
| `/check-setup` | Check your computer, your portal connection and your profile against the latest templates, and bring them up to date with you: it asks for each missing or out-of-date profile detail, after your yes each time |
| `/call-prep JOB-1234` | Prepare for a vendor call (Module 02) |
| `/build-resume JOB-1234` (several IDs, or `all`) | Build resumes (Module 03; the batch run for several) |
| `/email-draft JOB-1234` (optional situation 1-4) | Draft the recruiter email in Gmail (Module 04); you review and send |
| `/email-follow-up` (Job IDs, a date, or nothing for what's due) | Draft follow-ups in the same Gmail thread |
| `/email-sent` | Check which drafts you actually sent (records the dates), which recruiters replied and which follow-ups went out, and list the drafts not sent |
| `/my-progress` (optional number of days) | Your progress: jobs, calls, resumes, emails drafted and sent, submissions, applications |

The sentences below still work too.

### Sentences

Type these starters in Claude Code's Code tab, opened in this folder. The files in brackets are the ones the module needs; your tracker is your portal, and there is nothing to attach.

**Browse the jobs.** Open your portal in your browser. Filter by priority, niche, portal, pipeline status, C2C status (Verified, Unverified: anything not yet verified, or Unknown: empty), work arrangement, date found, minimum hourly rate (under More), whether the recruiter's name, email or phone is known, and industry (below). Click a job for every field and the full description; arrow keys (or j and k) move between jobs, "Pick" collects Job IDs, and the "Copy Module command" buttons copy a ready-to-paste line such as `Run Module 03 (Resume Generator) for JOB-1014`. See [Your portal](#your-portal).

**Industries.** Jobs found from the industry-tags release on carry two columns: Industry (the industries the posting names; a lower level in brackets, such as "(Preferred)") and Industry Need (Required, Preferred, Not required or None; "Not read" when the posting could not be read for it). In your portal, press "Pick your industries" (under Industries, in the last row of filters) and tick the industries you have experience in; your picks are kept in this browser and Reset does not clear them. Industry fit then sorts every job into Your industry, No industry needed, Another industry preferred or Needs another industry, and hides only the last by default (untick or tick any of them). Industry need, beside it, filters by the Industry Need cell. Nothing is ever left out of your feed because of industry; older rows without the columns count as No industry needed.

**Choose.** Give the Job IDs you want to the next module. You can also mark jobs SHORTLIST (optional; no module requires it).

**Vendor call (Module 02)**: `Prepare JOB-1014 for vendor call.` [your Candidate Profile]
- The briefing checks the tracker: if this recruiter already has one of your resumes it tells you, and for a similar role it offers to use that resume as the background for the call (the answers still follow this job's description).
- It starts with a fact check: it lists blank or stale Vendor Call Facts (education, where each job was worked, sponsorship, lowest rate, references and so on) so you can fill them before the call. Each answer carries a tag: PROFILE, JOB, CONFIRM or NEEDS JOB.
- Practice or answer questions during the call. Say `practice` for a mock screening, or give no Job ID for general answers without a tracker update. When the call ends, type `The call is finished.`; the Notes then record claims, rate and terms, right to represent, and what you owe the vendor.

**Resume (Module 03)**: `Run Module 03 for JOB-1014.` [your Candidate Profile]; can be done before or after the call.
- It checks the matching technology folder first and reuses a resume scoring 85% or more by copying it into the job's folder; otherwise it writes the resume content, renders a three-page Word resume in your chosen template with `Tools/resume_render.py`, runs `Tools/resume_check.py` on it until it passes, and shows the ATS score.
- Resume look: set `Resume template:` on the Marketing profile page of your portal (or ask Claude) to classic, modern, compact, executive, two_line, banner, hanging, rail, grid or spotlight (blank = classic). See them in the `Resume Templates` folder (start with `00 - All templates at a glance.pdf`); `python Tools/resume_render.py templates` lists them. All are ATS-safe except hanging (section titles in Word frames) and grid (skills in a two-column table). The renderer fits every resume onto exactly three pages; it needs Microsoft Word on Windows or LibreOffice on a Mac to measure pages, and without them it renders at the template's normal size and says so. Each resume gets a `<name>.json` content file beside it, so a reused resume can be re-rendered in your current template.
- Resumes are always Word files (.docx). Say `also make a PDF` when you run Module 03 if you want a PDF copy too; it is saved beside the Word file, and the tracker keeps pointing to the Word file.
- Resumes are saved as `Documents/Job Application Workflow/Resumes/<Technology>/<Specialty>/<JOB-#### - Client (via Staffing company)>/<Name>_<Position title>.docx`, the same way on Windows and Mac.
- Only technology folders in `Tools/resume_categories.json` are searched for reuse. If you made folders yourself, or the list was reset, run `python Tools/resume_path.py sync` once (`python3` on a Mac): it adds every folder already in your Resumes folder to the list, and never moves or deletes anything. A batch run does this for you.
- Industry-fit check: before writing anything it checks that at least one of your employers' industries can realistically use the job's core tools. If none can, it stops and records "Resume not generated" in the tracker Notes instead of inventing experience.
- Heads-up check: before it creates a new resume it looks for earlier resumes made for the same recruiter or staffing company. A different technology gets a one-time warning; a similar role offers to update that resume instead.
- It records the resume in the tracker: Resume Filename, Resume Path (the folder the resume is saved in, without the file name) and RESUME CREATED. The first time a job's Resume Path is set (by Module 03 or in your portal), the tracker tool also fills Resume Created Date with that day, so your progress shows the day each resume was made. It also ends with a line `RESUME PATH: <folder or link>`; if the tracker update could not run (for example your portal could not be reached), copy that line, open the job in your portal, press Paste next to Resume path, then Save.

**Many resumes at once (batch run)**: `Follow "Run Notes/BATCH_RUN.md" for all my RESUME NEEDED jobs.` (or name the Job IDs) [your Candidate Profile]
- For Claude Code. It runs Module 03 for each job in a small helper of its own and records every result in the tracker at the end. You answer one question first: the plan, with any duplicate, same-recruiter or already-built job to decide.
- One-time setup: the helper is `.claude/agents/resume-helper.md`. It loads when Claude Code is opened in this folder; to use it from any folder, copy it to `~/.claude/agents/` (Windows: `C:\Users\<you>\.claude\agents\`). Start a new session after copying.
- In tests the helpers used about a third fewer tokens per resume than general-purpose helpers doing the same jobs, and more in large runs, where the old way's main conversation grows with every helper report.

**Email (Module 04)**: `Run Module 04 for JOB-1014.` [your Candidate Profile]. It asks what happened with the recruiter and writes a different email for each case. The resume is attached only after you have actually reached the recruiter.
1. Called and they picked up: call follow-up email, resume attached.
2. Called and no answer: "tried reaching you" email, no resume.
3. No call logged (also when a phone number is listed): short introduction email, no resume. Module 04 picks this one itself unless a call is logged or you say you called.
4. They replied or asked for your resume: reply email, resume attached.

- Before drafting a new email it searches your Gmail sent mail for that recruiter's address. Every email still reads as a first email; a 2nd or 3rd one to the same recruiter is shorter (40 to 70 words: the role, one skill line). It asks first when the recruiter has written to you, when your earlier email followed a call, or when your resume went to them about a different technology. At most 3 intro emails per recruiter in 60 days while they have not replied. Shared inboxes (careers@, jobs@) are emailed too, with the same limit; noreply@ never.
- When a run covers several jobs and some get no draft: a job that does not fit your profile is listed with the reason and marked SKIPPED only after you confirm. Fixable ones (no email, no resume, the 3-email limit) are never skipped; they get a dated Notes line with the reason. Several jobs of one recruiter in one run: only the best one is emailed (tier, then rate, then fewer years asked; the next one if the best cannot be drafted), and the others never are.
- If a phone number is listed you can still call; the email does not wait for it. If the recruiter picks up, log the call and run Module 04 again for case 1 (resume attached). Each run gives 3 differently worded versions; pick one and a Gmail draft is created. Attach the resume if the connector could not (cases 1 and 4), review, and send it yourself.
- Every first email names 1 to 3 of the job's required tools (from the job description only) and your years, in 50 to 80 words, like a quick note. It names a client only when the job's industry matches one in your profile. It may add a short friendly line or, rarely, a short reaction to the role, never both. Before any draft, a fresh reader checks that no email reads as AI-written. When the posting asks for a resume, it offers to send yours in one line (nothing is attached). It uses the subject line a posting asks for. `Tools/email_check.py` checks each email before the draft is created.
- Emails end with your first name and email only. Say "include my phone" (or LinkedIn) to add them.

**Follow up (Module 04)**: `Follow up on JOB-1003.` or several Job IDs, or `Follow up on the emails from 2026-10-22.` or `What needs a follow-up?`
- It reads the Gmail conversation with that recruiter (read-only) and decides from who wrote last. No reply yet: a short reply in the same thread, no resume, asking the hourly rate range (and whether it is C2C) when the tracker does not have them, otherwise asking about visa limitations. The recruiter asked for your resume: a reply with the resume attached (or it tells you to run Module 03 first). The recruiter asked a question: a reply using only facts from your profile.
- It never drafts when your email was never sent, when the recruiter said the role is filled, or after 2 follow-ups with no reply (no limit once the recruiter has replied). Up to 10 jobs per run; one email per recruiter. Drafts only; you review and send.
- APPLIED means your resume was submitted by any route: a portal, or a case 1 or 4 email with the resume attached. An email without a resume (case 2 or 3) is not an application.
- It also records the day you actually sent each first email (Email Sent Date), when it finds it in your sent mail, the day the recruiter first replied (**Reply Date**; auto-replies do not count), and the follow-ups that went out (a "Follow-up sent: #N" line in Notes).
- When a recruiter's reply says they submitted you to the client, it asks "Mark JOB-#### as submitted?" and fills **Submitted Date** only after your yes. You can also fill it yourself in your portal when a recruiter tells you by phone. Module 02 then knows you were already submitted to that client (through any vendor), so you are never submitted twice.

**Check my sent emails (Module 04)**: `Check my sent emails.` Module 04 looks in your Gmail sent mail (read-only) for every job whose email was drafted but not yet recorded as sent, matching each job by its own email thread (not just the recruiter, who may have emails about several jobs), records the Email Sent Date, and lists the drafts you have not sent yet. Then, for your sent emails of the last 30 days, it reads each thread to record the day the recruiter first replied (Reply Date) and which of your follow-ups went out. It never drafts or sends anything. You can also fill Email Sent Date yourself in your portal; Reply Date comes from Gmail only. You rarely need to ask: at the end of every email or follow-up run, Module 04 also does a small automatic send check (5 recruiters per run, taking turns through your drafts of the last 14 days, not counting today's) and reports it in one line.

## Your portal

Open the portal address from your welcome message in your browser, press **Sign in to your portal** and sign in with your email: a one-time code arrives by email from Cloudflare, which guards the portal (look in spam if it does not arrive within a minute). It shows your tracker and saves your changes straight away.

- **Where things are:** the tabs at the top are your jobs and, if the person who onboarded you turned it on, **Training**. Click your name at the top right to open your menu: **Connect my tools**, **Exclusions**, **Marketing profile** and **Sign out** are there. **Filters** and **Reload** sit in the top bar.

- **Editing:** change your tracker only here or through the modules. Mark a job APPLIED here yourself, right after you apply (Dice auto-apply marks its own); Claude will not do it for you. Open a job and use its **Edit** panel: mark SHORTLIST, mark APPLIED today, skip or reopen a job (with a reason), set the applied and follow-up dates, set the Resume Path, fix the recruiter name, email and phone, and add a dated note. It refreshes itself when a module updates the tracker.
- **Unseen jobs:** every job starts as unseen. A job counts as seen only when you act on it: change its status, skip it, mark it SHORTLIST or APPLIED, edit its dates, recruiter, resume path or notes, pick it, copy one of its prompts (call-prep, build-resume, email-draft) for it, or press "Mark seen". Merely opening a job does not count. The "Only unseen" filter works as your inbox.
- **Progress chips:** each card shows Call, Resume and Email. Filled means done (hover for the date), dashed means not yet. Call shows how many vendor calls are logged and the first one's date; Resume and Email come from the Resume Filename or Resume Path and Email Drafted Date columns. "Drafted" means the Gmail draft was made, not that you sent it. The small x beside a done Resume or Email step clears it if it was added by mistake (a logged call cannot be cleared; add a note instead).
- **Log a vendor call:** after every call with a recruiter, whoever started it, open the job, press "Log a vendor call", pick who called and the day, and write what was discussed (required: rate, client, next step). It adds a dated line to Notes and never changes the status: a call is an event, not a stage, and a job can have several. Your coordinator's status page counts these calls.
- **Why a tier:** hover the tier badge on a card to see what is missing, for example "Missing: rate partial; no recruiter phone".
- **Compact** shows two-line cards so about twice as many jobs fit on screen.
- **Good to know:** every change needs the internet; if the portal cannot be reached, nothing is saved and you can try again. If a module changed the job after you opened it, the portal says so and reloads, and you repeat the edit; nothing is overwritten.

## Connecting your tools (/connect)

Claude's modules and Dice auto-apply work on your portal: each tracker step is sent there. They need to be connected once on each computer (the person who onboarded you sends the portal address in a welcome message):
1. Open Claude Desktop's Code tab in this folder and type **`/connect`**. It asks you to open your portal in your browser and sign in, then click your name at the top right and choose **Connect my tools**. The portal copies the setup for you and says "Copied. Go back to Claude and say done."
2. Go back to Claude and say **done**. Claude reads the setup from your clipboard itself (never paste it into the chat) and says `CONNECTED: as <you> (<n> jobs, ...)`. On a Mac, `/connect` uses `python3`.
3. `/connect` also runs Dice auto-apply's health check (the `dice-auto-apply` folder beside this one). If it needs setting up, Claude says so in one line; it is only needed if you use Dice auto-apply.

Run `python Tools/setup_check.py` to see `tracker: on your portal, as <you>`. Until you connect, every tracker command stops with "Your tools are not connected to your portal. Type /connect". On a new computer or a new copy of this folder, type `/connect` again. For a computer you stop using, type `/connect` and say "disconnect".

Resume files stay on your computer, and their checks still run there. Every tracker step needs the internet; if the portal cannot be reached, the step stops with a plain message and nothing is changed.

## Skipping a job

`Skip JOB-1014: rate too low.` The job stays in the tracker, its Pipeline Status becomes SKIPPED, your reason goes in the Skip Reason column (as "Manual: ...") and a dated line goes in Notes. To undo it: `Reopen JOB-1014.` In your portal use "Skip...".

## Chat apps (limited)

Claude Projects, claude.ai chat, ChatGPT and Custom GPTs can run the module prompts if you paste the prompt and the job's details from your portal and attach your profile, but they cannot run the workflow on your computer or reach your portal, so:
- the checks the modules run (`tracker_tool.py`, `email_check.py`, `resume_check.py`) are skipped or done by hand, which is less reliable;
- resumes are not rendered to three pages or saved in your `Resumes` folders, and your tracker is not updated: you download files and make the changes in your portal yourself;
- the batch run does not work at all (it needs Claude Code).

Use them only when you cannot use Claude Code, and expect to do more by hand.

## For AI assistants

- The tracker is the candidate's portal: `tracker_path.txt` says `platform`; pass that word where a command takes the tracker (the tools send each command to the portal). When a tool says the tools are not connected, tell the candidate to type /connect.
- The Master Tracker is the single source of truth. Every job has one permanent Job ID (JOB-0001...; feed jobs are JOB-1001 and up). Never change or reuse an ID.
- Pipeline Status moves forward only: REVIEW > SHORTLIST (optional) > RESUME NEEDED > RESUME CREATED > EMAIL DRAFTED > APPLIED > CLOSED (SKIPPED = dropped). Modules 03 and 04 never move it backward and ask before working on a SKIPPED or CLOSED job. CALL READY, VENDOR CALLED and FOLLOW-UP are retired; an old row that still holds one counts as the status it moves to (`TRACKER_CONTRACT.md`). Follow-ups are recorded in Notes ("Follow-up #N" drafted, "Follow-up sent: #N" sent); `tracker_tool.py followups` lists the ones due today: the latest email went out in the last 2 working days, no reply, fewer than 2 follow-ups sent.
- A vendor call is an event, not a status: log it only with `python Tools/tracker_tool.py call platform JOB-#### --by recruiter|me [--date YYYY-MM-DD] --note "<what was discussed>"` (Module 02 after the candidate describes the call; the candidate otherwise uses the portal's "Log a vendor call"). It never changes Pipeline Status. Never record a Vendor Call Date or a call any other way.
- Resume Path holds the folder of the job's resume, without the file name; the file is `<Resume Path>/<Resume Filename>`. Module 03 fills it when it records the resume (`tracker_tool.py set` checks the file is in that folder, or finds it in the job's folder); the user can change it in their portal. No other module writes to it.
- Module 02 reads the description and your Vendor Call Facts, runs a fact check before the call, and afterwards logs the call (who started it, the day and what was discussed) and the call notes under labels (Call claims, Rate and terms, Authorization and availability, Right to represent, Owed to vendor). Module 03 reads the description and only the "Call claims" line of those notes and writes the Resume Filename. Module 04 reads the recruiter email and phone, and (for cases 1 and 4 only) the resume filename, asks which of its four situations applies, and creates the draft.
- If a prompt asks for something that is missing (Job ID, tracker, profile, a recruiter email), ask the user; never guess or invent it. Obey each module's "must NOT" list: never send email, never apply to jobs, never invent contact details, pay, work authorization or experience.
- Never mark a job APPLIED, even when asked: only the candidate does that, in their portal (a job's Edit panel), after actually applying; Dice auto-apply records its own applications. Never set EMAIL DRAFTED or an Email Drafted Date except in Module 04, right after creating the Gmail draft (the tool needs its Gmail thread). If the candidate asks you to mark jobs applied or drafted, tell them to do it in their portal. `tracker_tool.py set` refuses these and Claude's settings deny them through `edit`.
- Change the tracker only through `Tools/tracker_tool.py` (and Dice auto-apply), or the candidate in their portal; never any other way.
- Edits (the portal's command; Claude may not use it for APPLIED, EMAIL DRAFTED, Applied Date or Email Drafted Date) use `python Tools/tracker_tool.py edit platform JOB-#### --set "Field=Value" [--note ...] [--reason ...]`. Fields: Pipeline Status, Resume Filename, Resume Path, Applied Date, Follow-Up Date, Email Drafted Date, Email Sent Date, Submitted Date, Recruiter Name, Recruiter Email, Recruiter Phone (calls are logged with `call`, never through `edit`). It writes the dated Notes lines other modules rely on (for example "recruiter email ... supplied by me", which Module 04 uses to choose "Hi," or "Hi Name,"). It refuses a Recruiter Email that is not a plain address, a Recruiter Name that is description text, and a Recruiter Phone with no number. Put where a contact came from in `--note`, not in the cell.
- Skip: `python Tools/tracker_tool.py skip platform JOB-1014 --reason "<reason>"` (undo: `reopen`). A job already APPLIED needs the user's OK first (`--force`). To count skipped jobs: `skipped`.
- Check contact cells across the tracker: `python Tools/tracker_tool.py check-contacts platform`. A "name does not match the address" line is not an error; look at that job by hand.
- What was done in a period: `python Tools/tracker_tool.py report platform [--since YYYY-MM-DD] [--until YYYY-MM-DD]` (default: the last 7 days): jobs received, vendor calls, resumes, emails drafted with and without a resume, follow-ups, applied, skipped, and days from the work day received to first contact. The workday runs from 17:00 to 17:00 Mountain: a job from the 17:00 run (its Run Timestamp) counts as received on the next working day, when you work on it; what you did counts on the day you did it. It counts the date columns and the dated Notes lines, so every `set --note` starts with the date (added automatically when missing).

## Files

| File | Purpose |
|---|---|
| `0 - Setup.txt` | One-time guided setup |
| `0b - Profile.txt` | Builds or updates your Candidate Profile ("Build my profile") |
| `requirements.txt` | The Python packages the tools need (`pip install -r requirements.txt`) |
| `Tools/profile_check.py` | Checks your Candidate Profile: ready for resumes and emails, or (`--level call`) which Vendor Call Facts are blank or out of date |
| `Tools/profile_tool.py` | Keeps the profile file in this folder equal to the profile on your portal: `pull` downloads it, `save --section "<heading>"` sends the sections Claude changed with you, `first-move` uploads the file once when your portal has no profile yet |
| `Tools/setup_check.py` | Checks Python, packages, Word or LibreOffice, workflow updates, your portal connection, your profile and the Resumes folder; `--fix` installs the packages; `--connect` and `--disconnect` are /connect's steps |
| `Tools/self_update.py` | Brings this copy up to the latest version of `main` when a Claude Code session starts (the hook in `.claude/settings.json` runs it; see [Getting updates](#getting-updates)). It only moves forward and never changes your own files; a copy on any other branch is left alone |
| `2`–`4 - *.txt` | The three prompts |
| `CLAUDE.md` | Points Claude Code at this README and the prompts when it opens this folder |
| `.claude/skills/<name>/SKILL.md` | The commands (`/setup`, `/connect`, `/build-resume`...), as Claude Code skills; each one follows the prompt or tool it names |
| `.claude/settings.json` | Lets Claude Code run the workflow's checks and its routine, self-protecting updates (tracker updates that only move forward, saving resumes) without asking each time. Editing a job by hand, skipping or reopening a job, deleting rows and one-time setup changes always ask. Your portal is not affected |
| `Master Job Tracker - TEMPLATE.xlsx` | The tracker's layout (Master Tracker, JD Store, Excluded Jobs, Dashboard), kept for reference and for the portal's Download as Excel copies. Candidates do not use it |
| `TRACKER_CONTRACT.md` | The rules every program that writes a tracker follows (for developers) |
| `Tools/platform_client.py`, `Tools/platform_connect.py` | Send each tracker command to your portal; store this computer's portal connection (Windows Credential Manager or the Mac Keychain) |
| `Tools/tracker_store.py`, `Tools/tracker_store_db.py` | The tracker storage layer the portal runs (for developers) |
| `Tools/tracker_server.py`, `Start Tracker Viewer.bat`, `Start Tracker Viewer.command` | Retired: the old local tracker viewer. The launchers only point you to your portal; they will be removed |
| `Candidate Profile - TEMPLATE.txt` | Personal details, employers, vendor-call facts |
| `Run Notes/BATCH_RUN.md` | Instructions for a batch resume run (many Module 03 jobs in one session) |
| `.claude/agents/resume-helper.md` | The small helper a batch run uses, one per job |
| `Run Notes/token_usage.py` | Totals the tokens of a session and its helpers from the Claude Code logs, to compare runs |
| `Tools/tracker_tool.py` | Reads or changes ONE job on your portal: get, list, summary, related, followups, drafted-notes, skipped, check-contacts, set/edit, skip/reopen, plus commands the portal and the job search use; `report` shows what was done in a period; `unsent` lists drafted emails not yet recorded as sent |
| `Tools/contact_clean.py` | The one definition of a clean Recruiter Name, Email and Phone cell. `python Tools/contact_clean.py --selftest` checks it |
| `Tools/email_check.py` | Suggests a wish line, sign-off and ask for each email, checks each email (years claim, JD tools, word count, wording) and flags near-copies in a batch. Without it Module 04 checks by hand |
| `Tools/resume_path.py` | Chooses the resume folder, saves the resume, finds and copies reusable resumes, lets Module 04 find a job's resume file |
| `Tools/resume_render.py` | Builds the Word resume from Module 03's content file in the candidate's template, fitted to three pages |
| `Resume Templates/` | Sample PDFs of every resume template with a made-up candidate, to help you choose. Rebuild them with `python Tools/resume_samples.py` after changing a template |
| `Tools/resume_templates.json` | The resume templates (fonts, sizes, colours, spacing, layout). Add or adjust a template here, no code change needed |
| `Tools/resume_check.py` | Checks the finished Word resume against its template: layout, bullets, wording rules, tool limits, word count, ATS score. Without it Module 03 checks by hand |
| `Tools/resume_categories.json` | Your technology folders for resumes. Created from a starting list the first time a resume tool runs, then grows as Module 03 adds technologies; it is yours and not part of the repository. Edit it to rename a folder |

## Troubleshooting

- **"I cannot access the tracker":** check that Claude Code is opened in the `application-workflow` folder and run `python Tools/setup_check.py`: its tracker line should say you are on your portal. If it says "not connected", type `/connect`. If your portal cannot be reached, check your internet connection and try again.
- **Recruiter emails** are often missing from postings. The modules never guess an address; add it by hand if Module 04 reports it missing.
- **Gmail draft has no attachment:** expected for large files; the module tells you which file to attach.
- **Possible duplicates:** a job on more than one portal (often under different staffing firms) has separate rows marked "Possible duplicate of JOB-####: Review". Compare them yourself.
- **Resumes:** bullets are generated from the job description. Confirm that every statement is true for you before using it, and review every email before sending.

Known limits: the helper scripts were tested on Windows and in a Chromium-based browser. Not tested: Safari or Firefox. Gmail connectors differ in what they allow; if yours cannot search, create threaded drafts or attach files, the prompt says so and falls back to showing the text or telling you which file to attach.
