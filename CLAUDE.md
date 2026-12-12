# Working rules for this repository

The folders have their own CLAUDE.md files for their tasks (`application-workflow/`, `dice-auto-apply/`); these rules apply to all of them. The owner's publisher (Module 01) is no longer here: since 2026-12-11 it is the `publisher/` folder of the private portal repository (Job-Application-Portal), and the runs use that folder. `.gitignore` still lists `publisher/` for the old local folder until it is removed.

## Branches: never work on main

These rules are for changes to files git tracks (code, prompts, skills, docs, templates). A candidate's own working files are not tracked (`platform.json`, `tracker_path.txt`, their Candidate Profile, resumes; their tracker is on their portal): updating those needs no branch.

- Before the first edit of a tracked file, check the branch (`git branch --show-current`). If it is `main`, create a branch first: `git switch -c <short-change-name>` (for example `viewer-rate-filter`). Uncommitted changes come along to the new branch.
- One branch per change. Commit on that branch, push it, and open a pull request into `main`. Never merge the pull request yourself unless the owner says to.
- Never commit or push directly to `main`. The pre-commit hook ([.githooks/pre-commit](.githooks/pre-commit)) refuses commits on `main`. Do not bypass it with `ALLOW_MAIN=1` or `--no-verify` unless the owner asks for that specific commit.
- If you find you already made changes on `main`, stop, move them to a branch with `git switch -c`, and tell the owner.

The hook is installed once per clone with `git config core.hooksPath .githooks`.
