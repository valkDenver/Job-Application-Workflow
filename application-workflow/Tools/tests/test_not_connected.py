"""Portal-only candidate tools (Excel retirement, step 1): without a portal connection (platform_client.backend() == "none") every
candidate path refuses with one plain line and never reads or writes a workbook. Offline, temporary folders, synthetic data only.

  python Tools/tests/test_not_connected.py      prints "all tests passed"
"""
import contextlib, hashlib, io, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
sys.path.insert(0, os.path.join(HERE, "golden"))
sys.path.insert(0, HERE)
import tracker_tool as T
import fixtures as F  # sets TRACKER_BACKEND=excel for the fixture build; each test pops it while it runs the candidate path
import platform_client

FAIL = []


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


class NotConnected:
    """A client whose switch says not connected; any call to the platform is a failure."""
    class PlatformError(Exception):
        pass

    def backend(self):
        return "none"

    def run(self, *a, **k):
        raise AssertionError("the platform must not be called")


@contextlib.contextmanager
def candidate_computer():
    saved = os.environ.pop("TRACKER_BACKEND", None)
    try:
        yield
    finally:
        if saved is not None:
            os.environ["TRACKER_BACKEND"] = saved


def digest(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def captured(fn):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn()
    return rc, buf.getvalue()


def test_tracker_tool_refuses():
    with tempfile.TemporaryDirectory() as d:
        wb = F.build_tracker(T, d)
        before = digest(wb)
        with candidate_computer():
            for args in (["get", wb, "JOB-1001"], ["set", wb, "JOB-1001", "--set", "Notes=x"], ["summary", wb]):
                rc, out = captured(lambda: T.main(args, client=NotConnected()))
                check(f"{args[0]}: exit 2", rc == 2, (rc, out))
                check(f"{args[0]}: the plain line", out.strip() == "REFUSED: " + platform_client.NOT_CONNECTED, out)
        check("the workbook is unchanged", digest(wb) == before)


def test_tracker_server_refuses():
    import tracker_server
    with tempfile.TemporaryDirectory() as d:
        wb = F.build_tracker(T, d)
        opened = []
        real = tracker_server.open_server
        tracker_server.open_server = lambda *a, **k: opened.append(a)
        try:
            with candidate_computer():
                try:
                    tracker_server.main([wb, "--no-browser"], client=NotConnected())
                    code = None
                except SystemExit as e:
                    code = e.code
        finally:
            tracker_server.open_server = real
        check("the viewer helper stops with the plain line", code == platform_client.NOT_CONNECTED, code)
        check("no port opened", not opened, opened)


def test_resume_path_refuses():
    import resume_path
    with tempfile.TemporaryDirectory() as d:
        wb = F.build_tracker(T, d)
        with candidate_computer():
            try:
                resume_path.job_companies(wb, "JOB-1001", client=NotConnected())
                why = None
            except resume_path.Refused as e:
                why = str(e)
        check("resume_path refuses with the plain line", why == platform_client.NOT_CONNECTED, why)


def main():
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
            except Exception as e:  # noqa: BLE001
                import traceback
                FAIL.append(f"{name}: {type(e).__name__}: {e}\n{traceback.format_exc()[-800:]}")
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        return 1
    print("all tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
