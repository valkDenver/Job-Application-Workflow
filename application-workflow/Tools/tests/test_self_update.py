"""Tests for Tools/self_update.py. Temporary repositories only: never the real repository, GitHub or the network.

  python Tools/tests/test_self_update.py      prints "all tests passed"

Task 3's tests import make_repos from here, so the tests only run under __main__.
"""
import contextlib, io, os, shutil, socket, stat, subprocess, sys, tempfile, threading, time
# A run from inside a git hook inherits GIT_DIR and friends, which would point every git command below at the outer repository
for _k in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_PREFIX"):
    os.environ.pop(_k, None)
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
    """A bare remote.git, an owner clone with one commit on main (pushed to main) and a candidate clone of main (as
    `git clone` of the default branch gives it), all under <tmp>. <files> ({path: text}) are extra files of the first commit. Returns (owner, candidate)."""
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
    g(owner, "push", "--quiet", "origin", "main:main")
    g(tmp, "clone", "--quiet", "--config", "core.autocrlf=false", "--branch", "main", remote, candidate)
    return owner, candidate


def push_main(owner, files, subject):
    """The owner ships a version: a commit on main, pushed."""
    commit(owner, files, subject)
    g(owner, "push", "--quiet", "origin", "main:main")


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
        push_main(owner, {README: "second\n"}, "Second commit")
        push_main(owner, {README: "third\n"}, "Third commit: the latest")
        line = S.update(cand)
        check("fast-forward: starts with the old version", line.startswith("Workflow updated from " + old + " to "), line)
        check("fast-forward: count and subject", "(2 change(s); latest: Third commit: the latest)." in line, line)
        check("fast-forward: the whole line", line == S.UPDATED.format(old=old, new=S.version(cand), count=2,
                                                                      subject="Third commit: the latest"), line)
        check("fast-forward: the README is the new one", read(cand, README) == "third\n", read(cand, README))
        check("fast-forward: HEAD is origin/main", g(cand, "rev-parse", "HEAD") == g(cand, "rev-parse", "origin/main")
              == g(owner, "rev-parse", "HEAD"))
        check("fast-forward: still on main", g(cand, "branch", "--show-current") == "main")
        check("fast-forward: then up to date", S.update(cand) == S.UP_TO_DATE.format(version=S.version(cand)))


def test_ignored_files_untouched():
    with temp() as tmp:
        owner, cand = make_repos(tmp)
        write(cand, "application-workflow/tracker_path.txt", "X")
        push_main(owner, {README: "second\n"}, "Second commit")
        line = S.update(cand)
        check("ignored file: the update ran", line.startswith("Workflow updated from "), line)
        check("ignored file: still X", read(cand, "application-workflow/tracker_path.txt") == "X")


def test_tracked_change_blocks():
    name = "application-workflow/2 - Call.txt"
    with temp() as tmp:
        owner, cand = make_repos(tmp, {name: "call\n"})
        write(cand, name, "my own words\n")
        push_main(owner, {README: "second\n"}, "Second commit")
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
        push_main(owner, {name: "the owner's\n"}, "Adds new.txt")
        before = state(cand)
        line = S.update(cand)
        check("untracked in the way: the line", line == S.REFUSED.format(
                                                                         version=S.version(cand)), line)
        check("untracked in the way: still X", read(cand, name) == "X")
        check("untracked in the way: nothing moved", state(cand) == before)


def test_single_branch_clone_gets_main():
    """The refspec is spelled out: a clone whose fetch setting names another branch still gets origin/main."""
    with temp() as tmp:
        owner, cand = make_repos(tmp)
        g(cand, "config", "remote.origin.fetch", "+refs/heads/dev:refs/remotes/origin/dev")
        push_main(owner, {README: "second\n"}, "Second commit")
        line = S.update(cand)
        check("single-branch: updated", line.startswith("Workflow updated from "), line)
        check("single-branch: HEAD is the owner's main", g(cand, "rev-parse", "HEAD") == g(owner, "rev-parse", "HEAD"))


def test_other_branches_silent():
    for how in (["switch", "--quiet", "-c", "some-change"], ["switch", "--quiet", "-c", "release"],
                ["switch", "--quiet", "-c", "dev"], ["switch", "--quiet", "-c", "main-notes"], ["switch", "--quiet", "--detach"]):
        with temp() as tmp:
            owner, cand = make_repos(tmp)
            g(cand, *how)
            push_main(owner, {README: "second\n"}, "Second commit")
            before, remote_before = state(cand), g(cand, "rev-parse", "origin/main")
            line = S.update(cand)
            check("other branch %s: no line" % how[-1], line == "", line)
            check("other branch %s: nothing moved" % how[-1], state(cand) == before)
            check("other branch %s: no fetch" % how[-1], g(cand, "rev-parse", "origin/main") == remote_before)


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
        push_main(owner, {README: "second\n"}, "Second commit")
        before = state(cand)
        line = S.update(cand)
        check("diverged (local commit): paused", line == S.PAUSED, line)
        check("diverged (local commit): nothing moved", state(cand) == before)
    with temp() as tmp:  # (b) main moved back one commit
        owner, cand = make_repos(tmp)
        first = g(owner, "rev-parse", "HEAD")
        push_main(owner, {README: "second\n"}, "Second commit")
        check("diverged (moved back): the update first", S.update(cand).startswith("Workflow updated from "))
        g(owner, "push", "--quiet", "--force", "origin", first + ":refs/heads/main")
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
        check("offline: the line", line == S.OFFLINE.format(reason="the latest version could not be reached", version=S.version(cand)), line)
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
        push_main(owner, {README: "second\n"}, "Second commit")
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
    check("source: no switch command", "def switch" not in src and '"switch"' not in src)
    check("source: git prompts off", "GIT_TERMINAL_PROMPT" in src and "GCM_INTERACTIVE" in src)
    check("constants", (S.BRANCH, S.REMOTE, S.FETCH_TIMEOUT) == ("main", "origin", 15))


ON = "workflow updates: on (main, version %s)"


def test_status_lines():
    with temp() as tmp:
        owner, cand = make_repos(tmp)
        check("status main: on", S.status_info(cand) == {"ok": True, "line": ON % S.version(cand), "fix": ""}, S.status_info(cand))
        remote_before, before = g(cand, "rev-parse", "origin/main"), state(cand)
        push_main(owner, {README: "second\n"}, "Second commit")
        check("status main, a new version pushed: still on", S.status_info(cand) == {"ok": True, "line": ON % S.version(cand), "fix": ""},
              S.status_info(cand))
        check("status: no fetch", g(cand, "rev-parse", "origin/main") == remote_before)
        check("status: nothing moved", state(cand) == before)
        write(cand, README, "my own words\n")
        check("status main, a tracked file changed: waiting", S.status_info(cand) == {
            "ok": False, "line": "workflow updates: waiting (you changed %s)" % README,
            "fix": "ask the person who onboarded you; updates start again when the file is back as it came"}, S.status_info(cand))
        check("status: the edit is kept", read(cand, README) == "my own words\n")
    with temp() as tmp:
        _owner, cand = make_repos(tmp)
        for branch in ("release", "dev", "some-change"):
            g(cand, "switch", "--quiet", "-c", branch)
            check("status %s: off, a development copy" % branch, S.status_info(cand) == {
                "ok": True, "line": "workflow updates: off (branch %s: a development copy)" % branch, "fix": ""}, S.status_info(cand))
    check("status not git: off, OK", S.status_info(None) == {
        "ok": True, "line": "workflow updates: off (not a git clone; README, Getting updates)", "fix": ""}, S.status_info(None))


def test_old_words_gone():
    names = [n for n in dir(S) if n.isupper()]
    for gone in ("OFF_MAIN", "STATUS_MAIN", "STATUS_MAIN_FIX", "SWITCHED"):
        check("constant %s is gone" % gone, gone not in names)
    check("no NOT_SWITCHED_ constants", not [n for n in names if n.startswith("NOT_SWITCHED")])
    for n in names:
        v = getattr(S, n)
        if isinstance(v, str):
            check("%s does not say release" % n, "release" not in v.lower(), v)


def test_unknown_argument():
    """main(["switch"]) (the old command) or any argument: the usage, exit 2, and no repository is looked at."""
    saved = S.repo_root, S.update
    asked = []
    S.repo_root = lambda start: asked.append(start) or "the-repo"
    S.update = lambda repo: asked.append(repo) or "One line."
    try:
        for args in (["switch"], ["--help"]):
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = S.main(args)
            check("argument %s: exit 2" % args, rc == 2, rc)
            check("argument %s: one usage line" % args, buf.getvalue() == S.USAGE + "\n", buf.getvalue())
    finally:
        S.repo_root, S.update = saved
    check("arguments: nothing was looked at", asked == [], asked)



def test_no_tracked_file_is_ignored():
    """No file git tracks is also matched by .gitignore: an update would change a file the ignore rules say is the candidate's own."""
    root = S.repo_root(S.TOOLS)
    if not root:
        print("  note: not a git clone, skipped")
        return
    code, out = S.git(root, "ls-files", "--cached", "--ignored", "--exclude-standard")
    check("no tracked file is ignored", code == 0 and out == "", out[:500])

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL)); sys.exit(1)
    print("all tests passed")
