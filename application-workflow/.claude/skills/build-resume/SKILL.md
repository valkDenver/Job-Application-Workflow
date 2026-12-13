---
description: Build my resume for one job, several jobs, or all jobs that need one
argument-hint: "JOB-#### [JOB-#### ...] | all"
---

Build resumes for: $ARGUMENTS
- One Job ID: run Module 03 for it, following `3 - Resume Generator.txt` in this folder.
- Two or more Job IDs, or "all": follow `Run Notes/BATCH_RUN.md` for those jobs ("all" means every RESUME NEEDED job).
- Nothing typed: ask which Job ID(s).
- First run python Tools/profile_tool.py pull (python3 on a Mac): it brings my profile file up to date with my portal. Show me its line only when it is not a plain "Up to date"; if it says nothing was changed because the file here differs from the portal's, stop and follow the rule for that line in `CLAUDE.md`. If it says nothing was sent or changed and names something else to do (more than one profile file here, the file is open or cannot be read, this folder cannot be written to), show me the line and stop; a line that says the local file is used, or that there is no profile on my portal yet, does not stop the run.
My tracker is on my portal; `tracker_path.txt` says `platform` once I am connected (missing: tell me to type /connect and stop). My Candidate Profile is the one "Candidate Profile - <name>.txt" in this folder, not the TEMPLATE or TestSample file (missing: tell me to run /profile and stop). Do not ask me for file names.
