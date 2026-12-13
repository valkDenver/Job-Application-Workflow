---
description: Check my computer, my portal connection and my Candidate Profile against the latest templates, and bring them up to date with me (asks before each change)
---

Run from this folder (python3 on a Mac). Change nothing without my yes, and ask one thing at a time.

1. CHECK. First run python Tools/profile_tool.py pull, so my profile file equals the profile on my portal; show me its line only when it is not a plain "Up to date". If it says there is no profile on my portal yet and I have a profile file here, ask me whether to upload that file to my portal, then run python Tools/profile_tool.py first-move. If it says nothing was changed because the file here differs from the portal's, follow the rule for that line in `CLAUDE.md` before going on. Then run python Tools/setup_check.py and python Tools/profile_check.py --level call. If the workflow updates line says not a git clone, tell me in one line that this copy does not update itself and that the README's Getting updates says how to get one that does. If everything is OK and neither lists anything, say so in one line and stop. Otherwise show me a short list of what needs doing, in plain words, one line each, grouped as Computer, Portal, Profile and Updates.

2. COMPUTER. Missing packages: ask for my OK, then run python Tools/setup_check.py --fix. Word or LibreOffice: tell me how to fix it (setup_check prints how); you cannot do this for me. Workflow updates waiting: tell me which files it names and to ask the person who onboarded me; never undo my change yourself.

3. PORTAL. "tracker: not connected to your portal": tell me to type /connect (it needs the portal address from my welcome message), and skip the rest of this step. A FIX line for tracker_path.txt: ask for my yes, then run python Tools/setup_check.py --fix. My tracker itself lives on my portal: never change it in any other way.

4. PROFILE. If there is no profile yet, tell me to type /profile to build it, and skip this step. Otherwise go through profile_check's lines in this order, following the RULES of `0b - Profile.txt` (facts only from my own words or my resume; never guess; never edit the TEMPLATE):
   - Employer of Record old layout or missing: offer to replace section 4 with the template's "4. MY EMPLOYER OF RECORD" section exactly as the template has it (if I say my employer is different, keep the template's field names and fill in my employer's values with me). A missing section: copy the template's section into my file and run python Tools/profile_tool.py save --section "4. MY EMPLOYER OF RECORD"; the portal adds it in the template's order.
   - MISSING (a field the template has and my profile does not): ask me for it, using the template's [...] hint for that field as the question. It goes in the same section and place as in the template, with the template's label. For an employer field, ask for each of my employers. I may say "leave it blank".
   - FIX: ask me for the value it needs (a date in the "Mon YYYY - Mon YYYY" form, a missing employer field, template text left in a field). Domain guidance and Seniority notes: draft them as `0b - Profile.txt` step 3 says, marked DRAFT, for me to accept or change.
   - STALE: ask whether the fact is still true or what it is now (a date that has passed: the new date). After I have reviewed the Vendor Call Facts, set "Facts last confirmed on" to today.
   - BLANK: ask each; "N/A" if it does not apply to me; I may skip any to leave it blank for now.
   For each section you change, show me only its changed lines; after my yes, write them to my "Candidate Profile - <name>.txt" and run python Tools/profile_tool.py save --section "<heading>" for that section (the heading as it is written in the file). Change nothing else in the file. If save answers "Not saved", or its line names something to do, follow the rule for that line in `CLAUDE.md` (a profile that was changed on the portal is pulled first; the same save is never just run again). When my profile is not on my portal yet (I am not connected, or I said no to the upload in step 1), skip the save: the whole file is uploaded later.

5. RE-CHECK. Run both checks again and tell me in one line what is still open (for example facts I chose to leave blank), or that everything is up to date.

6. UPDATES. If the workflow updates line says this copy follows main: ask for my OK, then run python Tools/self_update.py switch and tell me its line. If it switched, tell me to start a new session (the commands changed). If it did not, tell me its reason and change nothing.
