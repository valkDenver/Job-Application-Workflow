"""Tests for the tracker viewer helper's port binding: a port another helper still holds must count as busy (on Windows
SO_REUSEADDR used to let a second copy share it, so a forgotten old window could answer with stale code and data), and the
helper then moves on to the next port. Offline, 127.0.0.1 only.

  python Tools/tests/test_server_port.py      prints "all tests passed"
"""
import os, sys
os.environ["TRACKER_BACKEND"] = "excel"  # a test run never reaches a real platform (database mode)
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
sys.path.insert(0, TOOLS)
import tracker_server as S

FAIL = []


def check(name, ok, detail=""):
    if not ok:
        FAIL.append(name + (": " + str(detail)[:500] if detail else ""))


def test_second_bind_fails():
    first = S.ExclusiveServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = first.server_address[1]
    try:
        try:
            second = S.ExclusiveServer(("127.0.0.1", port), BaseHTTPRequestHandler)
            second.server_close()
            check("second helper cannot bind a port in use", False, f"bound {port} twice")
        except OSError:
            pass
    finally:
        first.server_close()


def test_old_style_helper_blocks():
    """An older helper (plain ThreadingHTTPServer, SO_REUSEADDR on) still holding the port: the new one must not share it."""
    old = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = old.server_address[1]
    try:
        try:
            new = S.ExclusiveServer(("127.0.0.1", port), BaseHTTPRequestHandler)
            new.server_close()
            check("new helper cannot share a port an older helper holds", False, f"bound {port} next to the old one")
        except OSError:
            pass
    finally:
        old.server_close()


def test_open_server_moves_on():
    first = S.ExclusiveServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = first.server_address[1]
    srv = None
    try:
        srv = S.open_server(port, tries=20, handler=BaseHTTPRequestHandler)
        check("open_server finds a port", srv is not None)
        if srv is not None:
            check("open_server skips the busy port", srv.server_address[1] != port, srv.server_address)
    finally:
        first.server_close()
        if srv is not None:
            srv.server_close()


def test_port_free_after_close():
    first = S.ExclusiveServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
    port = first.server_address[1]
    first.server_close()
    try:
        again = S.ExclusiveServer(("127.0.0.1", port), BaseHTTPRequestHandler)
        again.server_close()
    except OSError as e:
        check("a closed helper's port can be used again", False, e)


if __name__ == "__main__":
    for t in (test_second_bind_fails, test_old_style_helper_blocks, test_open_server_moves_on, test_port_free_after_close):
        t()
    if FAIL:
        print("FAILED:\n  " + "\n  ".join(FAIL))
        sys.exit(1)
    print("all tests passed")
