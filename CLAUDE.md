# Working rules for this repository

The folders have their own CLAUDE.md files for their tasks (`application-workflow/`, `dice-auto-apply/`); these rules apply to all of them. The owner's publisher (Module 01) is no longer here: since 2026-12-11 it is the `publisher/` folder of the private portal repository (Job-Application-Portal), and the runs use that folder. `.gitignore` still lists `publisher/` for the old local folder until it is removed.

## Branches: work starts from dev, main is what candidates have

Candidates' copies follow `main` and update themselves from it when a session starts (`application-workflow/Tools/self_update.py`). So `main` holds only what candidates should have, and unfinished work goes to `dev`.

These rules are for changes to files git tracks (code, prompts, skills, docs, templates). A candidate's own working files are not tracked (`platform.json`, `tracker_path.txt`, their Candidate Profile, resumes; their tracker is on their portal): updating those needs no branch.

- Before the first edit of a tracked file, check the branch (`git branch --show-current`). If it is `main` or `dev`, create a work branch from `dev` first: `git switch dev`, `git pull`, then `git switch -c <short-change-name>` (for example `viewer-rate-filter`). Uncommitted changes come along to the new branch.
- One branch per change. Commit on that branch, push it, and open a pull request into `dev`: `gh pr create --base dev ...`. GitHub's default branch stays `main`, because a new candidate's `git clone` takes the default branch; so every `gh pr create` must pass `--base dev`, or the pull request goes to `main`. Never merge a pull request yourself unless the owner says to.
- Shipping to candidates is a pull request from `dev` into `main` (`gh pr create --base main --head dev`), opened only when the owner says a feature is ready. It is the only pull request into `main`. `main` must always stay what candidates can use.
- Never commit or push directly to `main` or `dev`. The pre-commit hook ([.githooks/pre-commit](.githooks/pre-commit)) refuses commits on both. Do not bypass it with `ALLOW_MAIN=1` or `--no-verify` unless the owner asks for that specific commit.
- If you find you already made changes on `main` or `dev`, stop, move them to a branch with `git switch -c`, and tell the owner.

The hook is installed once per clone with `git config core.hooksPath .githooks`.
