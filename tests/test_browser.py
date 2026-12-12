"""The page in a real browser: the sidebar, the project pages, search and the address bar, at a wide window and at
phone width. These need Node and a Chrome that is already on the machine (nothing is downloaded). They skip, and do not
fail, when either is missing or when Chrome will not start (a locked-down sandbox). Set CHROME_BIN to point at a
browser, for example the headless shell that Playwright keeps in its cache.

The numbers asserted here are the ones the sample data in data/ gives. test_grouping.py checks the same table without a
browser."""
import glob
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PROJECT_IDS = ["api", "web", "mobile", "infra", "docs", "design", "other", "unsorted"]


def find_chrome():
    """(chrome binary or None, node or None). Looks only at what is already installed."""
    env = os.environ.get("CHROME_BIN")
    cands = [env] if env else []
    cands += sorted(glob.glob(os.path.expanduser("~/Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")), reverse=True)
    cands += sorted(glob.glob(os.path.expanduser("~/.cache/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell")), reverse=True)
    cands += ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]
    cands += [shutil.which(n) for n in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")]
    chrome = next((c for c in cands if c and os.path.exists(c)), None)
    return chrome, shutil.which("node")


def run_check(port, **env):
    chrome, node = find_chrome()
    if not chrome or not node:
        pytest.skip("no Chrome and Node already on this machine (nothing is downloaded by the tests)")
    p = subprocess.run([node, str(REPO / "tests" / "browser_check.mjs"), chrome, f"http://127.0.0.1:{port}/"],
                       capture_output=True, text=True, timeout=150, env=dict(os.environ, **env))
    lines = p.stdout.strip().splitlines()
    if not lines:
        pytest.skip("the browser check printed nothing (Chrome could not be driven here): " + p.stderr[:200])
    out = json.loads(lines[-1])
    if "error" in out and "debugging port" in out["error"]:
        pytest.skip("Chrome did not start here (a sandbox can stop it)")
    assert "error" not in out and not out["errors"], out
    return out


@pytest.mark.parametrize("size", ["mac", "phone"])
def test_sidebar_project_pages_search_and_address(served, size):
    mac = size == "mac"
    out = run_check(served.port, **({"WIDTH": "1400", "HEIGHT": "700"} if mac else {}))
    s, d = out["start"], out["deep"]
    assert out["ready"] and out["scrollWidth"] <= out["innerWidth"], out
    assert (s["navShown"], s["selectShown"]) == (mac, not mac)                # on a phone the sidebar is a drop-down
    assert s["options"] == [""] + PROJECT_IDS
    # the top block and the stale banner
    assert s["topHidden"] is False and s["allFirst"] == "start-top-wrap" and s["shown"] == ["start-all"]
    assert len(s["top"]) == 3 and "free tier" in s["top"][0] and "N4" in s["top"][0]
    assert s["stale"]["shown"] is True and "state.json was last updated" in s["stale"]["text"] and "6 hours" in s["stale"]["text"]
    assert len(s["sources"]) == 6 and s["decided"] == 12 and s["log"] == 17
    assert s["hasTextOnly"] == 0
    # the sidebar: All, the projects, Unsorted, in order, with Needs you / To do; an empty one is dimmed, not hidden
    assert [n[0] for n in s["nav"]] == [""] + PROJECT_IDS
    assert [n[1] for n in s["nav"]] == ["All", "api", "web", "mobile", "infra", "docs", "design", "Not a repo", "Unsorted"]
    assert [n[2] for n in s["nav"]] == ["13 / 21", "4 / 7", "5 / 5", "4 / 4", "3 / 4", "1 / 1", "0 / 0", "1 / 1", "0 / 3"]
    assert [n[0] for n in s["nav"] if n[3]] == ["design"]
    assert [n[0] for n in s["nav"] if n[4]] == [""]                            # All is the default
    # the All page: the count table (needs you, to do, running, loose ends, waiting to close)
    assert [t[0] for t in s["table"]] == PROJECT_IDS
    table = {t[0]: t[2:] for t in s["table"]}
    assert table["api"] == ["4", "7", "2", "2", "0"] and table["web"] == ["5", "5", "1", "1", "1"]
    assert table["mobile"] == ["4", "4", "1", "1", "1"] and table["design"] == ["0", "0", "0", "0", "0"]
    assert table["unsorted"] == ["0", "3", "1", "1", "0"] and table["docs"] == ["1", "1", "1", "0", "1"]
    assert s["running"] == ["run:search-index", "run:docs-sweep", "run:dark-colors", "run:load-test", "run:interviews"]
    # one project shows only its own items, in order, empty parts left out
    api = d["projects"]["api"]
    assert api["hash"] == "#start/api" and api["shown"] == ["start-project"] and api["current"] == ["api"] and api["title"] == "api"
    assert api["order"] == ["needs", "todo", "running", "loose"]
    assert api["parts"] == {"needs": ["need:N1", "need:N4", "need:N6", "need:N13"],
                            "todo": ["issue:133", "issue:120", "issue:119", "issue:118", "issue:115", "issue:114", "issue:112"],
                            "running": ["run:search-index", "run:load-test"], "loose": ["loose:LE-1", "loose:LE-4"]}
    assert api["open"] == []                                                    # every card starts folded
    web = d["projects"]["web"]
    assert web["order"] == ["needs", "todo", "running", "loose", "review"]
    assert web["parts"]["review"] == ["issue:124"] and web["open"] == []        # waiting to close starts collapsed
    assert d["projects"]["docs"]["parts"] == {"needs": ["need:N8"], "todo": ["issue:134"], "running": ["run:docs-sweep"],
                                              "review": ["issue:131"]}
    assert d["projects"]["unsorted"]["parts"] == {"todo": ["issue:137", "issue:136", "issue:135"], "running": ["run:interviews"],
                                                  "loose": ["loose:LE-5"]}
    assert d["projects"]["design"]["parts"] == {} and d["projects"]["design"]["order"] == []     # "Nothing here" only
    assert d["projects"]["other"]["title"] == "Not a repo"
    # two projects: under both, each naming the other
    assert api["tags"] == {"need:N4": "also web", "need:N13": "also web", "issue:133": "also infra", "issue:120": "also web",
                           "run:load-test": "also infra", "loose:LE-4": "also infra"}
    assert web["tags"]["need:N2"] == "also mobile" and web["tags"]["need:N4"] == "also api"
    assert d["projects"]["infra"]["tags"]["need:N3"] == "also mobile"
    for page in d["projects"].values():
        assert page["scrollWidth"] <= page["innerWidth"], page
    assert d["backToAll"] == {"hash": "#start", "shown": ["start-all"]}
    assert d["tableName"]["hash"] == "#start/docs" and d["tableCount"]["hash"] == "#start/mobile"
    assert d["reopened"]["open"] == ["need:N10"]                                # a card that was opened stays open
    # search
    for k in ("issueSearch", "hashSearch"):                                     # the number works with or without #
        assert d[k]["shown"] == ["start-results"] and d[k]["groups"]["issues"] == ["issue:125"], d[k]
        assert d[k]["tags"] == ["mobile"] and d[k]["scrollWidth"] <= d[k]["innerWidth"]
    assert d["cleared"]["shown"] == ["start-project"] and d["cleared"]["hash"] == "#start/mobile"   # back to what was chosen
    c = d["issueClick"]
    assert c["hash"] == "#start/mobile" and c["shown"] == ["start-project"] and c["hit"] == ["issue:125"] and c["search"] == ""
    n = d["needClick"]
    assert n["found"]["groups"]["needs"] == ["need:N3"] and n["found"]["tags"] == ["mobile, infra"]
    assert n["page"]["hash"] == "#start/mobile" and "need:N3" in n["page"]["open"] and n["page"]["hit"] == ["need:N3"]
    r = d["reviewClick"]
    assert r["hash"] == "#start/mobile" and "review" in r["open"] and r["hit"] == ["issue:129"]
    assert d["looseSearch"]["groups"]["loose"] == ["loose:LE-4"]
    assert d["runSearch"]["groups"]["running"] == ["run:search-index"]
    dec = d["decidedSearch"]
    assert dec["count"] == "1 of 12 decided match" and len(dec["decided"]) == 1 and "recipe parser library" in dec["decided"][0]
    assert d["noMatch"]["empty"] == ["Nothing matches."] and d["noMatch"]["count"] == "0 of 12 decided match"
    assert d["sideWhileSearching"]["hash"] == "#start/api" and d["sideWhileSearching"]["search"] == ""
    assert d["select"]["hash"] == "#start/docs"
    if mac:
        assert d["scrolled"]["y"] > 100 and abs(d["scrolled"]["top"] - d["scrolled"]["head"] - 8) < 3, d["scrolled"]   # the sidebar stays in view
    # the address bar
    loads = d["loads"]
    assert loads["#start/web"]["shown"] == ["start-project"] and loads["#start/web"]["title"] == "web"
    assert loads["#start/unsorted"]["title"] == "Unsorted"
    for bad in ("#start/nope", "#start/%zz", "#start"):                         # an unknown name is All
        assert loads[bad]["shown"] == ["start-all"] and loads[bad]["hash"] == "#start" and loads[bad]["current"] == [""], bad
    assert d["hashChange"]["title"] == "api"
