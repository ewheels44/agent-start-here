"""Start here: a small local server (standard library only) that shows one person's open questions, grouped by project.

Run:  python3 serve.py [--port 8765] [--host 127.0.0.1] [--data data] [--gh-repo owner/name]
Then open http://127.0.0.1:8765

How updates reach the page: the page opens one Server-Sent Events connection (/events). A poll loop looks at the data
files a few times a second (a local stat call). When one changed, the server rebuilds the view and pushes it to every
connected page. The server only reads: it never writes any file. The page makes no request to anything but this
server (no CDN, no web fonts).
"""
from __future__ import annotations

import argparse
import json
import signal
import socket
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import start_here  # noqa: E402
import watcher as watcher_mod  # noqa: E402

DEFAULT_PORT = 8765
DEFAULT_DATA = HERE / "data"
POLL_SECONDS = 0.2
KEEPALIVE_SECONDS = 15.0
PAGE_FILES = {
    "/": ("static/index.html", "text/html; charset=utf-8"),
    "/app.js": ("static/app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("static/app.css", "text/css; charset=utf-8"),
    "/favicon.svg": ("static/favicon.svg", "image/svg+xml"),
}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def log(msg: str) -> None:
    print(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}", flush=True)


def _is_ip(text: str) -> bool:
    """True for a bare IPv4 or IPv6 address (no names)."""
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            socket.inet_pton(family, text)
            return True
        except (OSError, ValueError):
            continue
    return False


def poll_forever(watcher: watcher_mod.Watcher, stop: threading.Event, interval: float = POLL_SECONDS) -> None:
    failures = 0
    while not stop.is_set():
        try:
            watcher.check()                  # file stat calls only
            failures = 0
            stop.wait(interval)
        except Exception:                    # a bad file must never kill the poller
            failures += 1
            log(f"unexpected error in the poller (try {failures}): " + repr(sys.exc_info()[1]))
            stop.wait(min(30.0, interval * (2 ** min(failures, 6))))


def make_handler(watcher: watcher_mod.Watcher, port_ref: dict, static_dir: Path = HERE):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "StartHere"

        def log_message(self, *a):
            pass

        def _host_ok(self) -> bool:
            # Names other than localhost are refused (DNS rebinding). Bound to the network (--host 0.0.0.0), a bare IP
            # address is also let in, so another machine on the network can open http://<this machine>:<port>.
            host = (self.headers.get("Host") or "").lower()
            if host in (f"127.0.0.1:{port_ref['port']}", f"localhost:{port_ref['port']}"):
                return True
            if port_ref.get("bind") in ("127.0.0.1", "localhost", "::1"):
                return False
            name, _, p = host.rpartition(":")
            if p != str(port_ref["port"]):
                return False
            return _is_ip(name.strip("[]"))

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if not self._host_ok():
                self._send(403, b"forbidden host", "text/plain; charset=utf-8")
                return
            path = urlparse(self.path).path
            if path in PAGE_FILES:
                rel, ctype = PAGE_FILES[path]
                try:
                    self._send(200, (static_dir / rel).read_bytes(), ctype)
                except OSError:
                    self._send(404, b"missing file", "text/plain; charset=utf-8")
            elif path == "/api/state":
                self._send(200, json.dumps(watcher.snapshot()).encode("utf-8"), "application/json; charset=utf-8")
            elif path == "/events":
                self._events()
            else:
                self._send(404, b"not found", "text/plain; charset=utf-8")

        def _events(self) -> None:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("X-Accel-Buffering", "no")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            last = -1
            try:
                while not getattr(self.server, "stopping", False):
                    ver = watcher.wait(last, KEEPALIVE_SECONDS)
                    if ver != last and ver > 0:
                        last = ver
                        data = json.dumps(watcher.snapshot())
                        self.wfile.write(f"event: update\ndata: {data}\n\n".encode("utf-8"))
                    else:
                        self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    stopping = False


def build_server(watcher: watcher_mod.Watcher, port: int, static_dir: Path = HERE, host: str = "127.0.0.1"):
    ref = {"port": port, "bind": host}
    srv = Server((host, port), make_handler(watcher, ref, static_dir))
    ref["port"] = srv.server_address[1]
    return srv


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Start here: open questions, grouped by project (127.0.0.1 unless --host says otherwise)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="address to listen on; 0.0.0.0 lets other machines on the network open the page")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="port to listen on (0 picks a free one)")
    ap.add_argument("--data", default=str(DEFAULT_DATA), help="the folder with the data files (default: data)")
    ap.add_argument("--gh-repo", default="",
                    help="optional: read open issues from `gh` for this repo (owner/name) instead of data/issues.json")
    args = ap.parse_args(argv)
    data_dir = Path(args.data)
    if not data_dir.is_dir():
        print(f"serve.py: the data folder {args.data} does not exist", file=sys.stderr)
        return 2
    gh = watcher_mod.GhIssues(args.gh_repo) if args.gh_repo else None
    watcher = watcher_mod.Watcher(start_here.Sources(data_dir=data_dir, gh=gh), gh)
    watcher.check()
    stop = threading.Event()
    srv = build_server(watcher, args.port, host=args.host)
    if gh:
        gh.start()
    threading.Thread(target=poll_forever, args=(watcher, stop), daemon=True).start()

    def quit_(*_):
        stop.set()
        if gh:
            gh.stop()
        srv.stopping = True
        watcher.wake()
        threading.Thread(target=srv.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, quit_)
    signal.signal(signal.SIGINT, quit_)
    log(f"Start here on http://{args.host}:{srv.server_address[1]}  (data: {args.data})")
    srv.serve_forever()
    log("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
