"""Keeps the view current without a second push channel.

How it works: the server's poll loop calls `Watcher.check()` about 5 times a second. check() only stats the files (a
cheap local call). When one changed it rebuilds the view, bumps the version, and wakes every connected /events client,
which gets the new view in its next push.

Optional: `GhIssues` reads open issues from the `gh` command line tool for a repo you name (`--gh-repo owner/name`). It
is off by default. It runs in one background thread, at most once a minute, never in the poll loop. If `gh` is
missing, fails, times out or answers with something unexpected, the page shows a short note in place of the list.
Nothing here writes anything.
"""
from __future__ import annotations

import json
import subprocess
import threading
import time

import start_here

GH_TTL = 60.0
GH_LIMIT = 100
CMD_TIMEOUT = 20.0


class CmdError(Exception):
    pass


def run_cmd(args: list, timeout: float = CMD_TIMEOUT) -> str:
    """Run a read-only command and return its output. CmdError with a short plain reason on any trouble."""
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        raise CmdError(f"{args[0]} is not installed")
    except subprocess.TimeoutExpired:
        raise CmdError(f"{args[0]} did not answer in {int(timeout)} s")
    except OSError as exc:
        raise CmdError(f"{args[0]} could not be run ({type(exc).__name__})")
    if p.returncode != 0:
        first = (p.stderr or p.stdout or "").strip().splitlines()[:1]
        raise CmdError(f"{args[0]} failed" + (": " + first[0][:100] if first else ""))
    return p.stdout


def gh_issues(run, repo: str, now: str) -> dict:
    """{"ok", "note", "items", "at"} for the open issues of `repo`. Never raises."""
    try:
        out = run(["gh", "issue", "list", "--repo", repo, "--state", "open", "--json", "number,title,labels,url",
                   "--limit", str(GH_LIMIT)])
        items = json.loads(out)
        if not isinstance(items, list):
            raise CmdError("gh gave an answer in an unexpected shape")
        return {"ok": True, "note": "", "items": items, "at": now}
    except CmdError as exc:
        return {"ok": False, "note": str(exc), "items": [], "at": now}
    except ValueError:
        return {"ok": False, "note": "gh gave an answer that is not JSON", "items": [], "at": now}
    except Exception as exc:                            # whatever else: a note, never a crash
        return {"ok": False, "note": "gh could not be read (" + type(exc).__name__ + ")", "items": [], "at": now}


def _same(a, b) -> bool:
    """Two gh answers hold the same thing. The read time ("at") is left out: it differs every time."""
    return {k: v for k, v in a.items() if k != "at"} == {k: v for k, v in b.items() if k != "at"}


class GhIssues:
    def __init__(self, repo: str, run=run_cmd, clock=time.time, ttl: float = GH_TTL):
        self.label = repo
        self.run = run
        self.clock = clock
        self.ttl = ttl
        self.version = 0
        self._result = {"ok": False, "note": "not read yet", "items": [], "at": None}
        self._at = None
        self._lock = threading.Lock()
        self._stop = threading.Event()

    def get(self) -> dict:
        with self._lock:
            return self._result

    def refresh(self, force: bool = False) -> bool:
        """Ask gh when the last answer is older than the time to live. Returns True if it asked."""
        now = self.clock()
        if not force and self._at is not None and now - self._at < self.ttl:
            return False
        res = gh_issues(self.run, self.label, start_here.iso_now(self.clock))
        with self._lock:
            if self._at is None or not _same(self._result, res):    # the version moves only when the answer differs
                self.version += 1
            self._result = res                                      # always keep the newest answer (its read time)
            self._at = now
        return True

    def start(self) -> None:
        def loop():
            while not self._stop.is_set():
                try:
                    self.refresh()
                except Exception:
                    pass
                self._stop.wait(5.0)
        threading.Thread(target=loop, daemon=True, name="gh-issues").start()

    def stop(self) -> None:
        self._stop.set()


class Watcher:
    def __init__(self, sources: start_here.Sources, gh: GhIssues = None):
        self.sources = sources
        self.gh = gh
        self.cond = threading.Condition()
        self.version = 0
        self.data = None
        self._key = None

    def check(self) -> bool:
        """Stat the files; rebuild the view when something changed. True if it did."""
        key = (self.sources.stamp(), self.gh.version if self.gh else 0)
        if key == self._key:
            return False
        self._key = key
        data = self.sources.build()
        with self.cond:
            self.data = data
            self.version += 1
            self.cond.notify_all()
        return True

    def snapshot(self) -> dict:
        with self.cond:
            return {"version": self.version, "start": self.data}

    def wait(self, last_version: int, timeout: float) -> int:
        with self.cond:
            if self.version == last_version:
                self.cond.wait(timeout)
            return self.version

    def wake(self) -> None:
        with self.cond:
            self.cond.notify_all()
