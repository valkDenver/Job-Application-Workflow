"""Tests for Tools/self_update.py. Temporary repositories only: never the real repository, GitHub or the network.

  python Tools/tests/test_self_update.py      prints "all tests passed"

Task 3's tests import make_repos from here, so the tests only run under __main__.
"""
import contextlib, io, os, shutil, socket, stat, subprocess, sys, tempfile, threading, time
os.environ["TRACKER_BACKEND"] = "excel"  # the rule for every test file (test_db_mode); these tests run no tracker tool

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import self_update as S

FAIL = []
GIT = ["git", "-c", "user.email=test@example.com", "-c", "user.name=Test", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
README = "application-workflow/README.md"


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:400] if detail else ""))


def g(repo, *args):
    """One git command in <repo>; returns its output. Stops the test when git fails."""
    r = subprocess.run(GIT + list(args), cwd=repo, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode:
        raise RuntimeError("git %s: %s" % (" ".join(args), r.stderr.decode("utf-8", "replace")))
    return r.stdout.decode("utf-8", "replace").strip()


def write(repo, rel, text):
    path = os.path.join(repo, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read(repo, rel):
    with open(os.path.join(repo, *rel.split("/")), encoding="utf-8", newline="") as f:
        return f.read()


def commit(repo, files, subject):
    """Writes <files> ({path: text}) in <repo> and commits them."""
    for rel, text in files.items():
        write(repo, rel, text)
    g(repo, "add", "-A")
    g(repo, "commit", "--quiet", "-m", subject)


def make_repos(tmp, files=None):
    """A bare remote.git, an owner clone with one commit on main (pushed to main and release) and a candidate clone on
    release, all under <tmp>. <files> ({path: text}) are extra files of the first commit. Returns (owner, candidate)."""
    remote = os.path.join(tmp, "remote.git")
    owner = os.path.join(tmp, "owner")
    candidate = os.path.join(tmp, "candidate")
    g(tmp, "init", "--quiet", "--bare", "--initial-branch=main", remote)
    g(tmp, "init", "--quiet", "--initial-branch=main", owner)
    g(owner, "config", "core.autocrlf", "false")
    g(owner, "remote", "add", "origin", remote)
    first = {".gitignore": "tracker_path.txt\n", README: "first\n"}
    first.update(files or {})
    commit(owner, first, "First commit")
    g(owner, "push", "--quiet", "origin", "main:main", "main:release")
    g(tmp, "clone", "--quiet", "--config", "core.autocrlf=false", "--branch", "release", remote, candidate)
    return owner, candidate


def push_release(owner, files, subject, also_main=False):
    commit(owner, files, subject)
    g(owner, "push", "--quiet", "origin", "main:release", *(["main:main"] if also_main else []))


def state(repo):
    """HEAD and every file outside .git, to compare before and after a call."""
    files = {}
    for root, dirs, names in os.walk(repo):
        if ".git" in dirs:
            dirs.remove(".git")
        for n in names:
            p = os.path.join(root, n)
            with open(p, "rb") as f:
                files[os.path.relpath(p, repo)] = f.read()
    return g(repo, "rev-parse", "HEAD"), files


@contextlib.contextmanager
def temp():
    tmp = tempfile.mkdtemp(prefix="self_update_test_")
    try:
        yield tmp
    finally:
        def writable(fn, path, _exc):  # git's object files are read-only on Windows
            try:
                os.chmod(path, stat.S_IWRITE)
                fn(path)
            except OSError:
                pass
        shutil.rmtree(tmp, onerror=writable)


def test_up_to_date():
    with temp() as tmp:
        _owner, cand = make_repos(tmp)
        before = state(cand)
        line = S.update(cand)
        check("up to date: the line", line == S.UP_TO_DATE.format(version=S.version(cand)), line)
        check("up to date: a version like 'a1b2c3d (2026-12-12)'", S.version(cand).startswith(before[0][:7])
              and S.version(cand).endswith(")") and " (20" in S.version(cand), S.version(cand))
        check("up to date: nothing moved", state(cand) == before)


def test_fast_forward_updates_files_and_reports():
    with temp() as tmp:
        owner, cand = make_repos(tmp)
        old = S.version(cand)
        push_release(owner, {README: "second\n"}, "Second commit")
        push_release(owner, {README: "third\n"}, "Third commit: the latest")
        line = S.update(cand)
        check("fast-forward: starts with the old version", line.startswith("Workflow updated from " + old + " to "), line)
        check("fast-forward: count and subject", "(2 change(s); latest: Third commit: the latest)." in line, line)
        check("fast-forward: the whole line", line == S.UPDATED.format(old=old, new=S.version(cand), count=2,
                                                                      subject="Third commit: the latest"), line)
        check("fast-forward: the README is the new one", read(cand, README) == "third\n", read(cand, README))
        check("fast-forward: HEAD is origin/release", g(cand, "rev-parse", "HEAD") == g(cand, "rev-parse", "origin/release")
              == g(owner, "rev-parse", "HEAD"))
        check("fast-forward: still on release", g(cand, "branch", "--show-current") == "release")
        check("fast-forward: then up to date", S.update(cand) == S.UP_TO_DATE.format(version=S.version(cand)))


def test_ignored_files_untouched():
    with temp() as tmp:
        owner, cand = make_repos(tmp)
        write(cand, "application-workflow/tracker_path.txt", "X")
        push_release(owner, {README: "second\n"}, "Second commit")
        line = S.update(cand)
        check("ignored file: the update ran", line.startswith("Workflow updated from "), line)
        check("ignored file: still X", read(cand, "application-workflow/tracker_path.txt") == "X")


def test_tracked_change_blocks():
    name = "application-workflow/2 - Call.txt"
    with temp() as tmp:
        owner, cand = make_repos(tmp, {name: "call\n"})
        write(cand, name, "my own words\n")
        push_release(owner, {README: "second\n"}, "Second commit")
        before = state(cand)
        line = S.update(cand)
        check("tracked change: the line names the file, unquoted", line == S.WAITING.format(files=name), line)
        check("tracked change: changed() lists it", S.changed(cand) == [name], S.changed(cand))
        check("tracked change: the edit is still there", read(cand, name) == "my own words\n")
        check("tracked change: nothing moved", state(cand) == before)


def test_files_text():
    check("files_text: one", S.files_text(["a"]) == "a", S.files_text(["a"]))
    check("files_text: three", S.files_text(["a", "b", "c"]) == "a, b, c", S.files_text(["a", "b", "c"]))
    check("files_text: five", S.files_text(["a", "b", "c", "d", "e"]) == "a, b, c and 2 more", S.files_text(list("abcde")))


def test_untracked_file_in_the_way():
    name = "application-workflow/new.txt"
    with temp() as tmp:
        owner, cand = make_repos(tmp)
        write(cand, name, "X")
        push_release(owner, {name: "the owner's\n"}, "Adds new.txt")
        before = state(cand)
        line = S.update(cand)
        check("untracked in the way: the line", line == S.OFFLINE.format(reason="git refused the update",
                                                                         version=S.version(cand)), line)
        check("untracked in the way: still X", read(cand, name) == "X")
        check("untracked in the way: nothing moved", state(cand) == before)


def test_main_branch_off():
    with temp() as tmp:
        owner, cand = make_repos(tmp)
        g(cand, "switch", "--quiet", "main")
        push_release(owner, {README: "second\n"}, "Second commit", also_main=True)
        before, remote_before = state(cand), g(cand, "rev-parse", "origin/release")
        line = S.update(cand)
        check("main: the off line", line == S.OFF_MAIN, line)
        check("main: nothing moved", state(cand) == before)
        check("main: no fetch", g(cand, "rev-parse", "origin/release") == remote_before)


def test_other_branches_silent():
    for how in (["switch", "--quiet", "-c", "some-change"], ["switch", "--quiet", "-c", "release-notes"],
                ["switch", "--quiet", "--detach"]):
        with temp() as tmp:
            owner, cand = make_repos(tmp)
            g(cand, *how)
            push_release(owner, {README: "second\n"}, "Second commit")
            before, remote_before = state(cand), g(cand, "rev-parse", "origin/release")
            line = S.update(cand)
            check("other branch %s: no line" % how[-1], line == "", line)
            check("other branch %s: nothing moved" % how[-1], state(cand) == before)
            check("other branch %s: no fetch" % how[-1], g(cand, "rev-parse", "origin/release") == remote_before)


def test_not_git():
    with temp() as tmp:
        check("not git: no top level", S.repo_root(tmp) is None, S.repo_root(tmp))
        check("not git: the off line", S.update(S.repo_root(tmp)) == S.OFF_NOT_GIT)
    with temp() as tmp:
        _owner, cand = make_repos(tmp)
        sub = os.path.join(cand, "application-workflow")
        check("repo_root: the top level from a folder inside", os.path.samefile(S.repo_root(sub), cand), S.repo_root(sub))


def test_diverged_no_change():
    with temp() as tmp:  # (a) a commit of the candidate's own, and a different one from the owner
        owner, cand = make_repos(tmp)
        commit(cand, {README: "the candidate's\n"}, "A local commit")
        push_release(owner, {README: "second\n"}, "Second commit")
        before = state(cand)
        line = S.update(cand)
        check("diverged (local commit): paused", line == S.PAUSED, line)
        check("diverged (local commit): nothing moved", state(cand) == before)
    with temp() as tmp:  # (b) the release moved back one commit
        owner, cand = make_repos(tmp)
        first = g(owner, "rev-parse", "HEAD")
        push_release(owner, {README: "second\n"}, "Second commit")
        check("diverged (moved back): the update first", S.update(cand).startswith("Workflow updated from "))
        g(owner, "push", "--quiet", "--force", "origin", first + ":refs/heads/release")
        before = state(cand)
        line = S.update(cand)
        check("diverged (moved back): paused", line == S.PAUSED, line)
        check("diverged (moved back): nothing moved", state(cand) == before)


def test_offline():
    with temp() as tmp:
        _owner, cand = make_repos(tmp)
        os.rename(os.path.join(tmp, "remote.git"), os.path.join(tmp, "gone.git"))
        before = state(cand)
        line = S.update(cand)
        check("offline: the line", line == S.OFFLINE.format(reason="the release could not be reached", version=S.version(cand)), line)
        check("offline: nothing moved", state(cand) == before)


def test_fetch_time_limit():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(5)
    held = []

    def accept():
        while True:
            try:
                held.append(server.accept()[0])  # accepted, never answered
            except OSError:
                return

    threading.Thread(target=accept, daemon=True).start()
    saved = S.FETCH_TIMEOUT
    try:
        with temp() as tmp:
            _owner, cand = make_repos(tmp)
            g(cand, "remote", "set-url", "origin", "http://127.0.0.1:%d/x.git" % server.getsockname()[1])
            before = state(cand)
            S.FETCH_TIMEOUT = 2
            start = time.time()
            line = S.update(cand)
            took = time.time() - start
            S.FETCH_TIMEOUT = saved
            check("time limit: the line", line == S.OFFLINE.format(reason="no answer in 2 s", version=S.version(cand)), line)
            check("time limit: under 10 seconds", took < 10, took)
            check("time limit: the server was reached", bool(held))
            check("time limit: nothing moved", state(cand) == before)
            server.close()
            for c in held:  # ends the fetch's helper program, which on Windows outlives the stopped fetch
                c.close()
            time.sleep(0.5)
    finally:
        S.FETCH_TIMEOUT = saved
        server.close()


def test_git_missing():
    with temp() as tmp:
        _owner, cand = make_repos(tmp)
        before = state(cand)
        saved = os.environ["PATH"]
        os.environ["PATH"] = ""
        try:
            code, out = S.git(cand, "rev-parse", "HEAD")
            root = S.repo_root(cand)
            line = S.update(cand)
            # main() with its two calls replaced: it starts at the temporary clone, never at the real repository
            # (on Windows a program can be found outside PATH, so "git is missing" is not a safe guard by itself).
            real_root, real_update = S.repo_root, S.update
            S.repo_root = lambda start: real_root(cand)
            S.update = lambda repo: real_update(repo) if repo is None else "main() reached a repository: " + str(repo)
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    rc = S.main([])
            finally:
                S.repo_root, S.update = real_root, real_update
        except Exception as e:  # noqa: BLE001
            code, out, root, line, rc = "raised", repr(e), "raised", None, None
        finally:
            os.environ["PATH"] = saved
        check("git missing: git() gives (None, '')", (code, out) == (None, ""), (code, out))
        check("git missing: no top level", root is None, root)
        check("git missing: update gives a string", line == "", line)
        check("git missing: main says updates are off", rc == 0 and buf.getvalue() == S.OFF_NOT_GIT + "\n", buf.getvalue())
        check("git missing: nothing moved", state(cand) == before)


def test_main_never_fails():
    saved = S.repo_root, S.update
    asked = []

    def run(update):
        S.repo_root = lambda start: asked.append(start) or "the-repo"
        S.update = update
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = S.main([])
        finally:
            S.repo_root, S.update = saved
        return rc, buf.getvalue()

    def boom(repo):
        raise RuntimeError("boom")

    seen = []
    check("main: prints the line", run(lambda repo: seen.append(repo) or "One line.") == (0, "One line.\n"))
    check("main: update gets repo_root's answer", seen == ["the-repo"], seen)
    check("main: repo_root starts at the Tools folder", bool(asked) and os.path.samefile(asked[0], TOOLS), asked)
    check("main: an empty line prints nothing", run(lambda repo: "") == (0, ""))
    rc, out = run(boom)
    check("main: update raising still returns 0", rc == 0 and len(out.splitlines()) <= 1, (rc, out))

    class Broken(io.StringIO):
        def write(self, _s):
            raise OSError("closed")

    S.repo_root, S.update = (lambda start: "the-repo"), (lambda repo: "One line.")
    try:
        with contextlib.redirect_stdout(Broken()):
            rc = S.main([])
    except Exception as e:  # noqa: BLE001
        rc = repr(e)
    finally:
        S.repo_root, S.update = saved
    check("main: print raising still returns 0", rc == 0, rc)


def test_update_never_raises():
    saved = S.git

    def boom(repo, *args):
        raise RuntimeError("boom")

    S.git = boom
    try:
        line = S.update("anywhere")
    except Exception as e:  # noqa: BLE001
        line = "raised " + repr(e)
    finally:
        S.git = saved
    check("update: an exception becomes one line", line == S.OFFLINE.format(reason="RuntimeError", version="unknown"), line)


def test_git_environment_and_time_limits():
    """git() never prompts (terminal, credential manager, SSH) and passes its time limit on."""
    saved = S.subprocess.run
    calls = []

    class Done:
        returncode = 0

    def fake_run(cmd, **kw):
        calls.append((cmd, kw))
        return Done()

    S.subprocess.run = fake_run
    try:
        S.git(".", "status")
        S.git(".", "status", timeout=3)
    finally:
        S.subprocess.run = saved
    env = calls[0][1].get("env") or {}
    check("git(): terminal prompts off", env.get("GIT_TERMINAL_PROMPT") == "0", env.get("GIT_TERMINAL_PROMPT"))
    check("git(): credential manager prompts off", env.get("GCM_INTERACTIVE") == "never", env.get("GCM_INTERACTIVE"))
    check("git(): SSH never prompts", env.get("GIT_SSH_COMMAND") == "ssh -o BatchMode=yes", env.get("GIT_SSH_COMMAND"))
    check("git(): the rest of the environment is kept", env.get("PATH") == os.environ.get("PATH"))
    check("git(): no pipe", calls[0][1].get("stderr") == subprocess.DEVNULL and calls[0][1].get("stdin") == subprocess.DEVNULL
          and calls[0][1].get("stdout") not in (None, subprocess.PIPE))
    check("git(): the default time limit is FETCH_TIMEOUT", calls[0][1].get("timeout") == S.FETCH_TIMEOUT, calls[0][1].get("timeout"))
    check("git(): a given time limit is used", calls[1][1].get("timeout") == 3, calls[1][1].get("timeout"))
    check("MERGE_TIMEOUT is 10", getattr(S, "MERGE_TIMEOUT", None) == 10, getattr(S, "MERGE_TIMEOUT", None))
    check("fetch and merge fit in the hook's 30 seconds", S.FETCH_TIMEOUT + getattr(S, "MERGE_TIMEOUT", 99) < 30)


def test_merge_has_its_own_time_limit():
    real = S.git
    seen = []

    def recording(repo, *args, **kw):
        seen.append((args[0], kw.get("timeout")))
        return real(repo, *args, **kw)

    with temp() as tmp:
        owner, cand = make_repos(tmp)
        push_release(owner, {README: "second\n"}, "Second commit")
        S.git = recording
        try:
            line = S.update(cand)
        finally:
            S.git = real
    check("merge limit: the update ran", line.startswith("Workflow updated from "), line)
    merges = [t for cmd, t in seen if cmd == "merge"]
    others = sorted(set(cmd for cmd, t in seen if cmd != "merge" and t is not None))
    check("merge limit: the merge passes MERGE_TIMEOUT", merges == [getattr(S, "MERGE_TIMEOUT", "missing")], merges)
    check("merge limit: every other command keeps the default", not others, others)
    check("merge limit: there was a fetch", "fetch" in [cmd for cmd, t in seen])


def test_no_command_that_discards():
    with open(os.path.join(TOOLS, "self_update.py"), encoding="utf-8") as f:
        src = f.read()
    for word in ("reset", "stash", "checkout", "clean", "rebase", "--force", "branch -D", "os.remove", "unlink", "rmtree"):
        check("source: no '%s'" % word, word not in src)
    check("source: --ff-only", "--ff-only" in src)
    check("source: git prompts off", "GIT_TERMINAL_PROMPT" in src and "GCM_INTERACTIVE" in src)
    check("constants", (S.BRANCH, S.REMOTE, S.FETCH_TIMEOUT) == ("release", "origin", 15))


def main_clone(tmp, name="candidate-main"):
    """A second candidate, cloned on main as the first candidates were: it has no local release branch."""
    cand = os.path.join(tmp, name)
    g(tmp, "clone", "--quiet", "--config", "core.autocrlf=false", "--branch", "main", os.path.join(tmp, "remote.git"), cand)
    return cand


ON = "workflow updates: on (release, version %s)"
SWITCHED = "Switched to releases (version %s). Updates now arrive when a session starts."
NOT_REACHED = "Not switched: the release could not be reached. Try again later. Nothing was changed."
GIT_REFUSED = "Not switched: git refused. Ask the person who onboarded you. Nothing was changed."


def test_status_lines():
    with temp() as tmp:
        owner, cand = make_repos(tmp)
        check("status release: on", S.status_info(cand) == {"ok": True, "line": ON % S.version(cand), "fix": ""}, S.status_info(cand))
        remote_before, before = g(cand, "rev-parse", "origin/release"), state(cand)
        push_release(owner, {README: "second\n"}, "Second commit")
        check("status release, a new release pushed: still on", S.status_info(cand) == {"ok": True, "line": ON % S.version(cand), "fix": ""},
              S.status_info(cand))
        check("status: no fetch", g(cand, "rev-parse", "origin/release") == remote_before)
        check("status: nothing moved", state(cand) == before)
        write(cand, README, "my own words\n")
        check("status release, a tracked file changed: waiting", S.status_info(cand) == {
            "ok": False, "line": "workflow updates: waiting (you changed %s)" % README,
            "fix": "ask the person who onboarded you; updates start again when the file is as released"}, S.status_info(cand))
        check("status: the edit is kept", read(cand, README) == "my own words\n")
    with temp() as tmp:
        _owner, cand = make_repos(tmp)
        g(cand, "switch", "--quiet", "main")
        check("status main: off, with the fix", S.status_info(cand) == {
            "ok": False, "line": "workflow updates: off (this copy follows main, version %s)" % S.version(cand),
            "fix": "type /check-setup to switch to releases"}, S.status_info(cand))
        g(cand, "switch", "--quiet", "-c", "some-change")
        check("status another branch: off, a development copy", S.status_info(cand) == {
            "ok": True, "line": "workflow updates: off (branch some-change: a development copy)", "fix": ""}, S.status_info(cand))
    check("status not git: off, OK", S.status_info(None) == {
        "ok": True, "line": "workflow updates: off (not a git clone; README, Getting updates)", "fix": ""}, S.status_info(None))


def test_switch_from_main():
    with temp() as tmp:  # (a) a clone of main, one commit ahead of the release, with no local release branch
        owner, _cand = make_repos(tmp)
        first = g(owner, "rev-parse", "HEAD")
        commit(owner, {README: "second\n"}, "Second commit, not released")
        g(owner, "push", "--quiet", "origin", "main:main")
        cand = main_clone(tmp)
        main_before = g(cand, "rev-parse", "main")
        check("switch (a): starts on main, ahead, no local release", g(cand, "branch", "--show-current") == "main"
              and main_before != first and "release" not in g(cand, "branch", "--format=%(refname:short)").split())
        code, text = S.switch(cand)
        check("switch (a): code 0 and the line", (code, text) == (0, SWITCHED % S.version(cand)), (code, text))
        check("switch (a): on release", g(cand, "branch", "--show-current") == "release")
        check("switch (a): HEAD is origin/release", g(cand, "rev-parse", "HEAD") == g(cand, "rev-parse", "origin/release") == first)
        check("switch (a): the files are the release's", read(cand, README) == "first\n", read(cand, README))
        check("switch (a): main is kept", g(cand, "rev-parse", "main") == main_before)
        check("switch (a): release follows origin/release", g(cand, "rev-parse", "--abbrev-ref", "release@{upstream}") == "origin/release")
        check("switch (a): the session-start update then works", S.update(cand) == S.UP_TO_DATE.format(version=S.version(cand)), S.update(cand))
        check("switch (a): the state is on", S.status_info(cand)["line"] == ON % S.version(cand))
    with temp() as tmp:  # (b) a local release one commit behind origin/release
        owner, cand = make_repos(tmp)
        first = g(owner, "rev-parse", "HEAD")
        push_release(owner, {README: "second\n"}, "Second commit", also_main=True)
        second = g(owner, "rev-parse", "HEAD")
        commit(owner, {README: "third\n"}, "Third commit, not released")
        g(owner, "push", "--quiet", "origin", "main:main")
        g(cand, "fetch", "--quiet", "origin", "main")
        g(cand, "switch", "--quiet", "main")
        check("switch (b): starts on main, ahead; local release behind", g(cand, "rev-parse", "release") == first
              and g(cand, "rev-parse", "HEAD") == g(owner, "rev-parse", "HEAD") != second)
        code, text = S.switch(cand)
        check("switch (b): code 0 and the line", (code, text) == (0, SWITCHED % S.version(cand)), (code, text))
        check("switch (b): on release", g(cand, "branch", "--show-current") == "release")
        check("switch (b): HEAD is origin/release", g(cand, "rev-parse", "HEAD") == g(cand, "rev-parse", "origin/release") == second)
        check("switch (b): the files are the release's", read(cand, README) == "second\n", read(cand, README))


def test_switch_refused_with_changes():
    name = "application-workflow/2 - Call.txt"
    with temp() as tmp:
        _owner, _cand = make_repos(tmp, {name: "call\n"})
        cand = main_clone(tmp)
        write(cand, name, "my own words\n")
        before = state(cand)
        code, text = S.switch(cand)
        check("switch with changes: code 2 and the line", (code, text) == (
            2, "Not switched: you changed %s. Ask the person who onboarded you. Nothing was changed." % name), (code, text))
        check("switch with changes: the edit is kept", read(cand, name) == "my own words\n")
        check("switch with changes: still on main", g(cand, "branch", "--show-current") == "main")
        check("switch with changes: nothing moved", state(cand) == before)


def test_switch_refused_off_main():
    for branch in ("some-change", "release"):
        with temp() as tmp:
            owner, cand = make_repos(tmp)
            if branch != "release":
                g(cand, "switch", "--quiet", "-c", branch)
            push_release(owner, {README: "second\n"}, "Second commit")
            before, remote_before = state(cand), g(cand, "rev-parse", "origin/release")
            code, text = S.switch(cand)
            check("switch on %s: code 2 and the line" % branch, (code, text) == (
                2, "Not switched: this copy is on %s. Nothing was changed." % branch), (code, text))
            check("switch on %s: same branch" % branch, g(cand, "branch", "--show-current") == branch)
            check("switch on %s: nothing moved" % branch, state(cand) == before)
            check("switch on %s: no fetch" % branch, g(cand, "rev-parse", "origin/release") == remote_before)
    check("switch, not git: code 2 and the line", S.switch(None) == (2, "Not switched: this copy is not a git clone. Nothing was changed."),
          S.switch(None))


def test_switch_no_release_yet():
    with temp() as tmp:  # the owner has not made the release branch yet
        owner, _cand = make_repos(tmp)
        g(owner, "push", "--quiet", "origin", "--delete", "release")
        cand = main_clone(tmp)
        before = state(cand)
        code, text = S.switch(cand)
        check("switch, no release yet: code 2, could not be reached", (code, text) == (2, NOT_REACHED), (code, text))
        check("switch, no release yet: still on main", g(cand, "branch", "--show-current") == "main")
        check("switch, no release yet: nothing moved", state(cand) == before)
    with temp() as tmp:  # no network
        _owner, _cand = make_repos(tmp)
        cand = main_clone(tmp)
        os.rename(os.path.join(tmp, "remote.git"), os.path.join(tmp, "gone.git"))
        before = state(cand)
        code, text = S.switch(cand)
        check("switch, offline: code 2, could not be reached", (code, text) == (2, NOT_REACHED), (code, text))
        check("switch, offline: still on main", g(cand, "branch", "--show-current") == "main")
        check("switch, offline: nothing moved", state(cand) == before)


def test_switch_untracked_in_the_way():
    name = "application-workflow/new.txt"
    with temp() as tmp:  # (a) no local release: git refuses the switch itself
        owner, _cand = make_repos(tmp)
        push_release(owner, {name: "the owner's\n"}, "Adds new.txt")  # on release, not on the remote's main
        cand = main_clone(tmp)
        write(cand, name, "X")
        before = state(cand)
        code, text = S.switch(cand)
        check("switch, untracked in the way (a): code 2, git refused", (code, text) == (2, GIT_REFUSED), (code, text))
        check("switch, untracked in the way (a): still X", read(cand, name) == "X")
        check("switch, untracked in the way (a): still on main", g(cand, "branch", "--show-current") == "main")
        check("switch, untracked in the way (a): nothing moved", state(cand) == before)
    with temp() as tmp:  # (b) a local release from before the file: the switch works, the merge is refused, back on main
        owner, cand = make_repos(tmp)
        g(cand, "switch", "--quiet", "main")
        push_release(owner, {name: "the owner's\n"}, "Adds new.txt")
        write(cand, name, "X")
        before, release_before = state(cand), g(cand, "rev-parse", "release")
        code, text = S.switch(cand)
        check("switch, untracked in the way (b): code 2, git refused", (code, text) == (2, GIT_REFUSED), (code, text))
        check("switch, untracked in the way (b): still X", read(cand, name) == "X")
        check("switch, untracked in the way (b): back on main", g(cand, "branch", "--show-current") == "main")
        check("switch, untracked in the way (b): nothing moved", state(cand) == before)
        check("switch, untracked in the way (b): the local release did not move", g(cand, "rev-parse", "release") == release_before)


def test_main_switch_prints_and_returns_the_code():
    """main(["switch"]) with repo_root replaced: it starts at a temporary clone, never at the real repository."""
    real_root = S.repo_root

    def run(cand):
        S.repo_root = lambda start: cand
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                rc = S.main(["switch"])
        finally:
            S.repo_root = real_root
        return rc, buf.getvalue()

    with temp() as tmp:
        _owner, cand = make_repos(tmp)
        rc, out = run(cand)  # on release: refused
        check("main switch: a refusal prints the line and returns 2",
              (rc, out) == (2, "Not switched: this copy is on release. Nothing was changed.\n"), (rc, out))
        g(cand, "switch", "--quiet", "main")
        rc, out = run(cand)
        check("main switch: prints the line and returns 0", (rc, out) == (0, SWITCHED % S.version(cand) + "\n"), (rc, out))
        check("main switch: on release", g(cand, "branch", "--show-current") == "release")
        rc, out = run(None)
        check("main switch, not git: 2", (rc, out) == (2, "Not switched: this copy is not a git clone. Nothing was changed.\n"), (rc, out))


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
