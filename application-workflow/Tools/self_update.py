"""Brings this copy of the workflow up to the owner's latest release when a Claude Code session starts.

  python Tools/self_update.py            prints at most one line for Claude and always exits 0
  python Tools/self_update.py switch     moves a copy that follows main to the release branch (/check-setup runs it);
                                         prints one line; exit code 0 = switched, 2 = not switched, nothing changed

It only ever moves forward: it fetches the release branch and fast-forwards to it (git merge --ff-only). It never
changes, replaces or takes away a file the candidate changed, and never a file git does not track (the tracker
connection, the Candidate Profile, resumes). When it cannot move forward it leaves everything as it is and says why
in one line. A copy on main gets one "off" line; a copy on any other branch is left alone, without a fetch.
setup_check.py shows the state with status_info, which never fetches.

Standard library and the git command only; no other Tool is imported.
"""
import os, subprocess, sys, tempfile

BRANCH = "release"
REMOTE = "origin"
FETCH_TIMEOUT = 15  # seconds the fetch, or any other git command, may take
MERGE_TIMEOUT = 10  # seconds the merge may take: with the fetch, under the hook's 30 seconds

UP_TO_DATE = "Workflow up to date ({version})."
UPDATED = "Workflow updated from {old} to {new} ({count} change(s); latest: {subject})."
OFF_NOT_GIT = "Workflow updates are off: this copy is not a git clone (README, Getting updates)."
OFF_MAIN = "Workflow updates are off: this copy follows main. Type /check-setup to switch to releases."
WAITING = "Workflow update waiting: you changed {files}. Type /check-setup."
PAUSED = "Workflow updates paused: this copy and the release have gone different ways. Ask the person who onboarded you."
OFFLINE = "Could not check for workflow updates ({reason}); working on {version}."

STATUS_ON = "workflow updates: on (release, version {version})"
STATUS_WAITING = "workflow updates: waiting (you changed {files})"
STATUS_WAITING_FIX = "ask the person who onboarded you; updates start again when the file is as released"
STATUS_MAIN = "workflow updates: off (this copy follows main, version {version})"
STATUS_MAIN_FIX = "type /check-setup to switch to releases"
STATUS_OTHER = "workflow updates: off (branch {branch}: a development copy)"
STATUS_NOT_GIT = "workflow updates: off (not a git clone; README, Getting updates)"

SWITCHED = "Switched to releases (version {version}). Updates now arrive when a session starts."
NOT_SWITCHED_BRANCH = "Not switched: this copy is on {branch}. Nothing was changed."
NOT_SWITCHED_NOT_GIT = "Not switched: this copy is not a git clone. Nothing was changed."
NOT_SWITCHED_CHANGED = "Not switched: you changed {files}. Ask the person who onboarded you. Nothing was changed."
NOT_SWITCHED_OFFLINE = "Not switched: the release could not be reached. Try again later. Nothing was changed."
NOT_SWITCHED_GIT = "Not switched: git refused. Ask the person who onboarded you. Nothing was changed."

TOOLS = os.path.dirname(os.path.abspath(__file__))


def git(repo, *args, timeout=None):
    """Runs git in <repo>. Returns (exit code, output without the last newline); (None, "") when git is not
    installed or gave no answer in <timeout> seconds (FETCH_TIMEOUT when not given). Never raises and never
    prompts: not in the terminal, not through the credential manager, not over SSH."""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GIT_SSH_COMMAND="ssh -o BatchMode=yes")
    try:
        # The output goes to a file, not a pipe: on Windows a fetch stopped at the time limit leaves its
        # git-remote-https child holding the pipe, and the wait for the output would then go past the limit.
        with tempfile.TemporaryFile() as out:
            r = subprocess.run(["git"] + list(args), cwd=repo, env=env, stdin=subprocess.DEVNULL, stdout=out,
                               stderr=subprocess.DEVNULL, timeout=FETCH_TIMEOUT if timeout is None else timeout)
            out.seek(0)
            text = out.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001  (git missing, the time limit, a folder that is not there)
        return None, ""
    if text.endswith("\n"):
        text = text[:-1]
    return r.returncode, text


def repo_root(start):
    """The git top level that holds <start>; None when there is none or git is missing."""
    code, out = git(start, "rev-parse", "--show-toplevel")
    return os.path.normpath(out) if code == 0 and out else None


def version(repo):
    """The current commit, for example "a1b2c3d (2026-12-12)"; "unknown" when git cannot say."""
    code, out = git(repo, "log", "-1", "--format=%h (%cs)")
    return out if code == 0 and out else "unknown"


def changed(repo):
    """The tracked files the candidate changed, as git names them (a name with a space comes unquoted)."""
    code, out = git(repo, "status", "--porcelain", "-z", "--untracked-files=no")
    if code != 0:
        return []
    files, entries, i = [], out.split("\0"), 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        files.append(entry[3:])
        if "R" in entry[:2] or "C" in entry[:2]:
            i += 1  # a renamed or copied file: the next entry is its old name
    return files


def files_text(files):
    """Up to three names joined by ", ", then " and N more"."""
    text = ", ".join(files[:3])
    if len(files) > 3:
        text += " and %d more" % (len(files) - 3)
    return text


def _remote_ref():
    return "refs/remotes/%s/%s" % (REMOTE, BRANCH)


def _fetch(repo):
    """Fetches the release branch into origin/release. Returns git's exit code; None when there was no answer in time."""
    # The refspec is spelled out so a single-branch clone gets origin/release too.
    code, _out = git(repo, "fetch", "--quiet", REMOTE, "+refs/heads/%s:%s" % (BRANCH, _remote_ref()))
    return code


def _update(repo):
    if not repo:
        return OFF_NOT_GIT
    code, branch = git(repo, "branch", "--show-current")
    if code == 0 and branch == "main":
        return OFF_MAIN
    if code != 0 or branch != BRANCH:
        return ""
    remote_ref = _remote_ref()
    old = version(repo)
    code = _fetch(repo)
    if code is None:
        return OFFLINE.format(reason="no answer in %d s" % FETCH_TIMEOUT, version=old)
    if code != 0:
        return OFFLINE.format(reason="the release could not be reached", version=old)
    code_head, head = git(repo, "rev-parse", "HEAD")
    code_new, target = git(repo, "rev-parse", remote_ref)
    if code_head != 0 or code_new != 0 or not head or not target:
        return OFFLINE.format(reason="the release could not be reached", version=old)
    if head == target:
        return UP_TO_DATE.format(version=old)
    code, _out = git(repo, "merge-base", "--is-ancestor", head, target)
    if code == 1:
        return PAUSED
    if code != 0:
        return OFFLINE.format(reason="git refused the update", version=old)
    files = changed(repo)
    if files:
        return WAITING.format(files=files_text(files))
    code, _out = git(repo, "merge", "--ff-only", "--quiet", remote_ref, timeout=MERGE_TIMEOUT)
    if code != 0:
        return OFFLINE.format(reason="git refused the update", version=version(repo))
    _code, count = git(repo, "rev-list", "--count", "%s..%s" % (head, target))
    _code, subject = git(repo, "log", "-1", "--format=%s")
    return UPDATED.format(old=old, new=version(repo), count=count or "?", subject=subject)


def update(repo):
    """The one line for the session start ("" for a branch that is left alone). Never raises."""
    try:
        return _update(repo)
    except Exception as e:  # noqa: BLE001
        try:
            now = version(repo)
        except Exception:  # noqa: BLE001
            now = "unknown"
        return OFFLINE.format(reason=type(e).__name__, version=now)


def status_info(repo):
    """The update state for setup_check: {"ok", "line", "fix"}. It reads this copy only and never fetches."""
    if not repo:
        return {"ok": True, "line": STATUS_NOT_GIT, "fix": ""}  # a ZIP copy works; it is not forced to become a clone
    code, branch = git(repo, "branch", "--show-current")
    if code == 0 and branch == "main":
        return {"ok": False, "line": STATUS_MAIN.format(version=version(repo)), "fix": STATUS_MAIN_FIX}
    if code != 0 or branch != BRANCH:
        return {"ok": True, "line": STATUS_OTHER.format(branch=branch or "none"), "fix": ""}
    files = changed(repo)
    if files:
        return {"ok": False, "line": STATUS_WAITING.format(files=files_text(files)), "fix": STATUS_WAITING_FIX}
    return {"ok": True, "line": STATUS_ON.format(version=version(repo)), "fix": ""}


def switch(repo):
    """Moves a copy that follows main to the release branch. Returns (0, line) when switched; (2, line) when not,
    and then the copy is as it was: on main, every file untouched."""
    if not repo:
        return 2, NOT_SWITCHED_NOT_GIT
    code, branch = git(repo, "branch", "--show-current")
    if code != 0:
        return 2, NOT_SWITCHED_GIT
    if branch != "main":
        return 2, NOT_SWITCHED_BRANCH.format(branch=branch or "no branch")
    files = changed(repo)
    if files:
        return 2, NOT_SWITCHED_CHANGED.format(files=files_text(files))
    remote_ref = _remote_ref()
    if _fetch(repo) != 0 or git(repo, "rev-parse", "--verify", "--quiet", remote_ref)[0] != 0:
        return 2, NOT_SWITCHED_OFFLINE
    if git(repo, "rev-parse", "--verify", "--quiet", "refs/heads/" + BRANCH)[0] == 0:
        code, _out = git(repo, "switch", "--quiet", BRANCH)
    else:
        code, _out = git(repo, "switch", "--quiet", "--track", "-c", BRANCH, "%s/%s" % (REMOTE, BRANCH))
    if code == 0:
        code, _out = git(repo, "merge", "--ff-only", "--quiet", remote_ref, timeout=MERGE_TIMEOUT)
    if code != 0:
        if git(repo, "branch", "--show-current") != (0, "main"):
            git(repo, "switch", "--quiet", "main")  # the branch had already changed: back to where it was
        return 2, NOT_SWITCHED_GIT
    return 0, SWITCHED.format(version=version(repo))


def main(argv=None):
    """Hook mode: prints the line when there is one. Always returns 0, so a session always starts.
    With "switch": prints switch's line and returns its code."""
    args = sys.argv[1:] if argv is None else list(argv)
    if args[:1] == ["switch"]:
        code, line = switch(repo_root(TOOLS))
        print(line)
        return code
    try:
        try:
            sys.stdout.reconfigure(encoding="utf-8")  # a commit subject may hold a character outside cp1252
        except Exception:  # noqa: BLE001
            pass
        line = update(repo_root(TOOLS))
        if line:
            print(line)
            sys.stdout.flush()
    except Exception:  # noqa: BLE001
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
