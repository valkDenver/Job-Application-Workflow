---
description: Check my computer, tracker and Candidate Profile against the latest templates, and bring them up to date with me (asks before each change)
---

Run from this folder (python3 on a Mac). Change nothing without my yes, and ask one thing at a time.

1. CHECK. Run python Tools/setup_check.py and python Tools/profile_check.py --level call. If everything is OK and neither lists anything, say so in one line and stop. Otherwise show me a short list of what needs doing, in plain words, one line each, grouped as Computer, Tracker and Profile.

2. COMPUTER. Missing packages: ask for my OK, then run python Tools/setup_check.py --fix. Word, LibreOffice, Google Drive or a tracker in the wrong place: tell me how to fix it (setup_check prints how); you cannot do these for me.

3. TRACKER. For each tracker FIX line that names a tracker_tool command (add-columns, extend-ranges): tell me in one line what it changes (from the FIX line), ask for my yes, ask me to close the tracker in Excel, then run exactly that command and show me its result line. Run add-columns before extend-ranges. If it says the workbook is open in Excel, ask me to close it and repeat. Never change the tracker in any other way.

4. PROFILE. If there is no profile yet, tell me to type /profile to build it, and skip this step. Otherwise go through profile_check's lines in this order, following the RULES of `0b - Profile.txt` (facts only from my own words or my resume; never guess; never edit the TEMPLATE):
   - Employer of Record old layout or missing: offer to replace section 4 with the template's "4. MY EMPLOYER OF RECORD" section exactly as the template has it (if I say my employer is different, keep the template's field names and fill in my employer's values with me).
   - MISSING (a field the template has and my profile does not): ask me for it, using the template's [...] hint for that field as the question. It goes in the same section and place as in the template, with the template's label. For an employer field, ask for each of my employers. I may say "leave it blank".
   - FIX: ask me for the value it needs (a date in the "Mon YYYY - Mon YYYY" form, a missing employer field, template text left in a field). Domain guidance and Seniority notes: draft them as `0b - Profile.txt` step 3 says, marked DRAFT, for me to accept or change.
   - STALE: ask whether the fact is still true or what it is now (a date that has passed: the new date). After I have reviewed the Vendor Call Facts, set "Facts last confirmed on" to today.
   - BLANK: ask each; "N/A" if it does not apply to me; I may skip any to leave it blank for now.
   For each section you change, show me only its changed lines and write them to my "Candidate Profile - <name>.txt" after my yes. Change nothing else in the file.

5. RE-CHECK. Run both checks again and tell me in one line what is still open (for example facts I chose to leave blank), or that everything is up to date.
