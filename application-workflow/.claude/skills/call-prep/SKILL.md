---
description: Prepare me for a vendor call about a job (fact check, briefing, Q&A sheet), then record the call
argument-hint: "JOB-####"
---

Run Module 02 for $ARGUMENTS: follow `2 - Vendor Call Assistant.txt` in this folder.
- First run python Tools/profile_tool.py pull (python3 on a Mac): it brings my profile file up to date with my portal. Show me its line only when it is not a plain "Up to date"; if it says nothing was changed because the file here differs from the portal's, stop and follow the rule for that line in `CLAUDE.md`. If it says nothing was sent or changed and names something else to do (more than one profile file here, the file is open or cannot be read, this folder cannot be written to), show me the line and stop; a line that says the local file is used, or that there is no profile on my portal yet, does not stop the run.
- My tracker is on my portal; `tracker_path.txt` says `platform` once I am connected (missing: tell me to type /connect and stop). My Candidate Profile is the one "Candidate Profile - <name>.txt" in this folder, not the TEMPLATE or TestSample file (missing: tell me to run /profile and stop). Do not ask me for file names.
- If I typed no Job ID, ask for it.
