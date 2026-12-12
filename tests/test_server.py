"""The server: starts on a free port, serves the page and the view data, and pushes an update after a data file
changes. Also the optional `gh` source, with a fake runner (nothing here calls the real gh)."""
import ast
import http.client
import json
import sys
import threading
import time
from pathlib import Path

import pytest

import serve
import start_here
import watcher as watcher_mod

REPO = Path(__file__).resolve().parent.parent


def get(port, path, host=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("GET", path, headers={"Host": host or f"127.0.0.1:{port}"})
    r = c.getresponse()
    return r.status, dict(r.getheaders()), r.read()


def read_events(port, out, started):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    c.request("GET", "/events", headers={"Host": f"127.0.0.1:{port}"})
    r = c.getresponse()
    out.append(("status", r.status, r.getheader("Content-Type")))
    started.set()
    buf = b""
    while True:
        chunk = r.fp.readline()
        if not chunk:
            return
        buf += chunk
        if chunk == b"\n" and buf.strip():
            for ln in buf.decode().splitlines():
                if ln.startswith("data: "):
                    out.append(("data", time.time(), json.loads(ln[6:])))
            buf = b""


def wait_for(pred, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


def test_the_page_and_its_files_are_served_with_a_strict_policy(served):
    for path, ctype in (("/", "text/html"), ("/app.js", "text/javascript"), ("/app.css", "text/css"), ("/favicon.svg", "image/svg+xml")):
        code, headers, body = get(served.port, path)
        assert code == 200 and headers["Content-Type"].startswith(ctype) and body, path
        assert "default-src 'none'" in headers["Content-Security-Policy"] and headers["Cache-Control"] == "no-store"
    html = get(served.port, "/")[2].decode()
    assert "http://" not in html.replace("http://www.w3.org", "") and "https://" not in html      # nothing fetched from elsewhere
    assert get(served.port, "/nope")[0] == 404
    assert get(served.port, "/static/../serve.py")[0] == 404 and get(served.port, "/serve.py")[0] == 404


def test_the_page_makes_no_request_to_anything_but_its_own_server():
    for f in ("static/index.html", "static/app.js", "static/app.css"):
        text = (REPO / f).read_text()
        for bad in ("cdn", "googleapis", "fonts.", "@import", "<link rel=\"preconnect"):
            assert bad not in text.lower(), (f, bad)
    js = (REPO / "static/app.js").read_text()
    assert "fetch(" not in js and "XMLHttpRequest" not in js and "new EventSource('/events')" in js


def test_state_endpoint_has_the_view(served):
    code, headers, body = get(served.port, "/api/state")
    d = json.loads(body)
    assert code == 200 and headers["Content-Type"].startswith("application/json") and d["version"] >= 1
    assert d["start"]["state"]["needs_you"][0]["id"] == "N1" and d["start"]["projects"][-1]["id"] == "unsorted"


def test_the_host_check_refuses_other_names(served):
    assert get(served.port, "/api/state", host="evil.example:%d" % served.port)[0] == 403
    assert get(served.port, "/api/state", host="127.0.0.1:1")[0] == 403
    assert get(served.port, "/api/state", host="localhost:%d" % served.port)[0] == 200
    assert get(served.port, "/api/state", host="10.0.0.5:%d" % served.port)[0] == 403       # bound to 127.0.0.1 only


def test_a_changed_file_reaches_the_page_over_events(served):
    out, started = [], threading.Event()
    threading.Thread(target=read_events, args=(served.port, out, started), daemon=True).start()
    assert started.wait(5)
    assert wait_for(lambda: any(o[0] == "data" for o in out))
    assert out[0][1] == 200 and out[0][2].startswith("text/event-stream")
    first = [o for o in out if o[0] == "data"][0][2]
    assert first["start"]["state"]["decided"][0]["q"] != "Brand new question"
    state = json.loads((served.data / "state.json").read_text())
    state["decided"].append({"date": "2026-12-12", "q": "Brand new question", "a": "yes"})
    t0 = time.time()
    (served.data / "state.json").write_text(json.dumps(state))
    assert wait_for(lambda: any(o[0] == "data" and o[2]["start"]["state"]["decided"][0]["q"] == "Brand new question" for o in out))
    pushed = [o for o in out if o[0] == "data" and o[2]["start"]["state"]["decided"][0]["q"] == "Brand new question"][0]
    assert pushed[1] - t0 < 3 and pushed[2]["version"] > first["version"]


def test_each_data_file_changing_reaches_the_page_and_an_untouched_poll_pushes_nothing(served):
    v0 = served.watcher.snapshot()["version"]
    time.sleep(0.3)
    assert served.watcher.snapshot()["version"] == v0                          # nothing changed, nothing pushed
    for i, name in enumerate(("log.md", "loose_ends.json", "runs.json", "issues.json", "projects.json")):
        before = served.watcher.snapshot()["version"]
        p = served.data / name
        p.write_text(p.read_text() + (" " if name.endswith("json") else "\n"))
        assert wait_for(lambda: served.watcher.snapshot()["version"] > before), name


def test_a_broken_file_while_running_gives_a_note_and_the_page_keeps_going(served):
    out, started = [], threading.Event()
    threading.Thread(target=read_events, args=(served.port, out, started), daemon=True).start()
    assert started.wait(5)
    (served.data / "state.json").write_text("{broken")
    assert wait_for(lambda: any(o[0] == "data" and o[2]["start"]["state"] is None for o in out))
    last = [o for o in out if o[0] == "data"][-1][2]["start"]
    assert "state.json" in last["state_note"] and last["log"] and last["issues"]
    (served.data / "state.json").unlink()
    assert wait_for(lambda: "not found" in served.watcher.snapshot()["start"]["state_note"])


def test_the_server_never_writes_the_data_files(served):
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in served.data.iterdir()}
    for path in ("/", "/api/state", "/app.js"):
        get(served.port, path)
    time.sleep(0.3)
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in served.data.iterdir()} == before


def test_main_with_a_data_folder_that_is_not_there_says_so(tmp_path, capsys):
    assert serve.main(["--data", str(tmp_path / "nope"), "--port", "0"]) == 2
    assert "does not exist" in capsys.readouterr().err


def test_the_code_uses_only_the_standard_library():
    std = set(sys.stdlib_module_names) if hasattr(sys, "stdlib_module_names") else None
    local = {"projects", "start_here", "watcher", "serve"}
    for f in ("serve.py", "start_here.py", "watcher.py", "projects.py"):
        tree = ast.parse((REPO / f).read_text())
        for node in ast.walk(tree):
            names = [a.name.split(".")[0] for a in node.names] if isinstance(node, ast.Import) else \
                    [node.module.split(".")[0]] if isinstance(node, ast.ImportFrom) and node.module else []
            for n in names:
                assert n in local or std is None or n in std, (f, n)


# ---------------------------------------------------------------- the optional gh source
def fake_gh(log, items=None, fail=None):
    def run(args):
        log.append(list(args))
        if fail:
            raise watcher_mod.CmdError(fail)
        return json.dumps(items if items is not None else [])
    return run


@pytest.mark.parametrize("failure", ["missing", "exit", "timeout", "notjson", "notlist"])
def test_a_failing_gh_gives_a_note_not_a_crash(failure):
    def run(args):
        if failure == "missing":
            raise watcher_mod.CmdError("gh is not installed")
        if failure == "exit":
            raise watcher_mod.CmdError("gh failed: not logged in")
        if failure == "timeout":
            raise watcher_mod.CmdError("gh did not answer in 20 s")
        return "this is not json" if failure == "notjson" else '{"a": 1}'
    res = watcher_mod.gh_issues(run, "o/r", "2026-01-01T00:00:00Z")
    assert res["ok"] is False and res["note"] and res["items"] == []


def test_run_cmd_turns_a_missing_program_and_a_nonzero_exit_into_a_plain_error():
    with pytest.raises(watcher_mod.CmdError, match="not installed"):
        watcher_mod.run_cmd(["definitely-not-a-real-program-xyz"])
    with pytest.raises(watcher_mod.CmdError, match="failed"):
        watcher_mod.run_cmd([sys.executable, "-c", "import sys; sys.stderr.write('boom'); sys.exit(3)"])
    with pytest.raises(watcher_mod.CmdError, match="did not answer"):
        watcher_mod.run_cmd([sys.executable, "-c", "import time; time.sleep(5)"], timeout=0.3)


def test_with_gh_the_issues_come_from_gh_and_only_open_ones_are_asked_for(data):
    log = []
    items = [{"number": 7, "title": "From gh", "labels": [{"name": "status:review"}, {"name": "area:docs"}],
              "url": "https://github.com/o/r/issues/7"}]
    gh = watcher_mod.GhIssues("o/r", run=fake_gh(log, items))
    gh.refresh()
    d = start_here.Sources(data_dir=data, gh=gh).build()
    assert [i["number"] for i in d["issues"]] == [7] and d["issues"][0]["review"] and d["issues"][0]["projects"] == ["docs"]
    assert d["issues"][0]["url"] == "https://github.com/o/r/issues/7" and d["issues_label"] == "o/r"
    assert d["sources"][-1]["name"] == "GitHub issues (o/r)" and d["issues_note"] == ""
    assert log == [["gh", "issue", "list", "--repo", "o/r", "--state", "open", "--json", "number,title,labels,url", "--limit", "100"]]


def test_with_gh_down_the_page_shows_a_note_in_place_of_the_list_and_the_rest_still_shows(data):
    gh = watcher_mod.GhIssues("o/r", run=fake_gh([], fail="gh is not installed"))
    gh.refresh()
    d = start_here.Sources(data_dir=data, gh=gh).build()
    assert d["issues"] == [] and "could not be read" in d["issues_note"] and "not installed" in d["issues_note"]
    assert d["state"] is not None and d["log"] and d["loose"]
    assert d["sources"][-1]["status"] == "unavailable"


def test_gh_is_asked_at_most_once_a_minute_and_an_unchanged_answer_does_not_bump_the_version():
    now, log = [1000.0], []
    gh = watcher_mod.GhIssues("o/r", run=fake_gh(log, []), clock=lambda: now[0])
    assert gh.refresh() is True and gh.version == 1
    now[0] += 59
    assert gh.refresh() is False and len(log) == 1
    now[0] += 2
    assert gh.refresh() is True and len(log) == 2 and gh.version == 1             # same answer: same version
    gh.run = fake_gh(log, [{"number": 1, "title": "t", "labels": []}])
    now[0] += 61
    gh.refresh()
    assert gh.version == 2


def test_the_watcher_rebuilds_when_gh_changes(data):
    now = [0.0]
    gh = watcher_mod.GhIssues("o/r", run=fake_gh([], []), clock=lambda: now[0])
    gh.refresh()
    w = watcher_mod.Watcher(start_here.Sources(data_dir=data, gh=gh), gh)
    assert w.check() is True and w.check() is False
    gh.run = fake_gh([], [{"number": 3, "title": "t", "labels": []}])
    now[0] += 100
    gh.refresh()
    assert w.check() is True and [i["number"] for i in w.snapshot()["start"]["issues"]] == [3]


def test_gh_is_off_unless_asked_for(data, monkeypatch):
    calls = []
    monkeypatch.setattr(watcher_mod, "run_cmd", lambda *a, **k: calls.append(a) or "[]")
    w = watcher_mod.Watcher(start_here.Sources(data_dir=data))
    w.check()
    assert calls == [] and w.snapshot()["start"]["issues_label"] == "issues.json"


@pytest.mark.parametrize("text, ok", [("10.0.0.5", True), ("127.0.0.1", True), ("::1", True), ("fe80::1", True),
                                       ("evil.example", False), ("localhost", False), ("", False), ("10.0.0", False)])
def test_only_a_bare_ip_address_is_let_in_when_the_server_listens_on_the_network(text, ok):
    assert serve._is_ip(text) is ok
