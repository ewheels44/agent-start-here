"""Reading the data files: every source gives a note when it is missing, empty, bad JSON or the wrong shape, and the
other sections still show. Old files without `projects` or `top` read as before."""
import json
import shutil
from pathlib import Path

import pytest

import projects as projects_mod
import start_here

REPO = Path(__file__).resolve().parent.parent
FILES = {"projects": "projects.json", "state": "state.json", "log": "log.md", "loose": "loose_ends.json",
         "runs": "runs.json", "issues": "issues.json"}
# which part of the view carries the note when that file is bad
NOTE_KEY = {"state": "state_note", "log": "log_note", "loose": "loose_note", "runs": "runs_note",
            "issues": "issues_note", "projects": "projects_note"}


def build(data):
    return start_here.Sources(data_dir=data).build()


def write(p, text):
    p.write_text(text, encoding="utf-8")
    return p


def test_the_sample_data_fills_every_section(data):
    d = build(data)
    assert d["state_note"] == d["log_note"] == d["loose_note"] == d["issues_note"] == d["runs_note"] == d["projects_note"] == ""
    assert 10 <= len(d["state"]["needs_you"]) <= 15
    assert 15 <= len(d["issues"]) <= 25
    assert len(d["running"]) >= 3 and len(d["loose"]) >= 3
    assert len(d["state"]["decided"]) >= 10 and len(d["log"]) >= 15
    assert len(d["state"]["top"]) == 3 and d["state"]["where"] and d["state"]["links"]
    assert [s["id"] for s in d["sources"]] == ["projects", "state", "log", "loose", "runs", "issues"]
    assert all(s["status"] == "ok" and s["read"] for s in d["sources"])


def test_the_view_is_plain_data_the_page_can_read(data):
    d = build(data)
    json.dumps(d)                                                   # no object that cannot be sent over /events
    assert d["projects"][-1] == {"id": "unsorted", "label": "Unsorted"}
    assert [p["id"] for p in d["projects"]][:2] == ["api", "web"]    # the file's order


def test_decided_log_loose_ends_and_issues_come_newest_first(data):
    d = build(data)
    dates = [x["date"] for x in d["state"]["decided"]]
    assert dates == sorted(dates, reverse=True)
    log = [r["date"] for r in d["log"]]
    assert log == sorted(log, reverse=True) and len(d["log"]) <= start_here.LOG_SHOWN
    times = [x["time"] for x in d["loose"]]
    assert times == sorted(times, reverse=True)
    assert "LE-6" not in [x["id"] for x in d["loose"]]               # resolved ones are not shown
    nums = [i["number"] for i in d["issues"]]
    assert nums == sorted(nums, reverse=True)
    assert d["loose"][0]["source"] == "session ended" and d["loose"][0]["suggest"] == "open an issue?"


def test_decided_ties_keep_file_order_and_the_log_skips_lines_that_are_not_events(data):
    state = json.loads((data / "state.json").read_text())
    state["decided"] = [{"date": "2026-01-01", "q": "first in file", "a": "a"}, {"date": "2026-01-01", "q": "second in file", "a": "b"}]
    write(data / "state.json", json.dumps(state))
    write(data / "log.md", "# header\n2026-01-01 | A | one | x\nnot a log line\n2026-01-02 | B | two |\n")
    d = build(data)
    assert [x["q"] for x in d["state"]["decided"]] == ["second in file", "first in file"]
    assert [r["who"] for r in d["log"]] == ["B", "A"] and d["log"][0]["where"] == ""


@pytest.mark.parametrize("what", ["missing", "empty", "bad_json", "wrong_shape"])
@pytest.mark.parametrize("key", ["projects", "state", "log", "loose", "runs", "issues"])
def test_a_bad_file_gives_a_note_and_the_other_sections_still_show(data, key, what):
    p = data / FILES[key]
    if what == "missing":
        p.unlink()
    elif what == "empty":
        p.write_text("   \n")
    elif what == "bad_json":
        p.write_text("{not json" if key != "log" else "just words, no log lines")
    else:
        p.write_text('"a string"' if key in ("state", "loose", "issues", "projects") else
                     ('{"runs": "oops"}' if key == "runs" else "x"))
    d = build(data)
    assert d[NOTE_KEY[key]], (key, what)
    if key == "state":
        assert d["state"] is None and d["log"] and d["loose"] and d["issues"] and d["running"]      # hand-written rows gone, runs.json stays
    elif key == "log":
        assert d["log"] == [] and d["state"] is not None and d["loose"] and d["issues"]
    elif key == "loose":
        assert d["loose"] == [] and d["state"] is not None and d["log"] and d["issues"]
    elif key == "runs":
        assert d["state"] is not None and [r["name"] for r in d["running"]] == ["load-test", "interviews"]  # only the written rows
    elif key == "issues":
        assert d["issues"] == [] and d["state"] is not None and d["log"] and d["loose"]
    else:
        assert d["projects"] == [{"id": "unsorted", "label": "Unsorted"}] and d["state"] is not None and d["issues"]
    status = {s["id"]: s["status"] for s in d["sources"]}[key]
    if not (key == "log" and what in ("bad_json", "wrong_shape")):      # a log of plain words reads fine, it just has no lines
        assert status != "ok"


def test_every_file_missing_still_gives_a_view(tmp_path):
    d = start_here.Sources(data_dir=tmp_path / "nothing-here").build()
    assert d["state"] is None and d["log"] == [] and d["loose"] == [] and d["issues"] == [] and d["running"] == []
    assert all(d[k] for k in ("state_note", "log_note", "loose_note", "issues_note", "runs_note", "projects_note"))
    json.dumps(d)


def test_wrong_types_inside_the_json_never_raise(data):
    write(data / "state.json", json.dumps({"needs_you": "oops", "running": [1, 2], "decided": [{"q": None}, "x"],
                                           "where": [{"group": "G", "items": [["only one"], 7]}], "links": [],
                                           "top": "no", "stale_hours": True}))
    write(data / "loose_ends.json", json.dumps({"checkpoints": "x", "loose_ends": [None, {"id": "L", "resolved": None}]}))
    write(data / "runs.json", json.dumps({"runs": [1, None, {"name": "r"}]}))
    write(data / "issues.json", json.dumps([None, 3, {"number": "x", "title": None, "labels": "no"},
                                           {"number": 4, "labels": [None, 5, {"name": None}, "area:api"]}]))
    d = build(data)
    assert d["state"]["needs_you"] == [] and d["state"]["running"] == [] and d["state"]["top"] == []
    assert d["state"]["decided"][0]["q"] == "" and d["state"]["stale_hours"] == 6
    assert d["state"]["where"] == [{"group": "G", "items": []}] and d["state"]["links"] == {}
    assert d["loose"][0]["id"] == "L" and d["checkpoint"] is None
    assert [r["name"] for r in d["running"]] == ["r"] and d["running"][0]["state"] == "working"
    assert [i["number"] for i in d["issues"]] == [4, 0]


def test_an_old_state_file_without_projects_or_top_still_reads(data):
    state = json.loads((data / "state.json").read_text())
    state.pop("top")
    for n in state["needs_you"] + state["running"]:
        n.pop("projects", None)
    write(data / "state.json", json.dumps(state))
    d = build(data)
    assert d["state"]["top"] == [] and all(n["projects"] == [] for n in d["state"]["needs_you"])
    assert d["state"]["needs_you"][0]["title"]


def test_top_shows_at_most_three_and_skips_entries_without_a_title(data):
    state = json.loads((data / "state.json").read_text())
    state["top"] = [{"title": "a"}, {"title": ""}, {"why": "no title"}, {"title": "b"}, {"title": "c"}, {"title": "d"}]
    write(data / "state.json", json.dumps(state))
    assert [t["title"] for t in build(data)["state"]["top"]] == ["a", "b", "c"]


def test_stale_hours_default_and_value(data):
    state = json.loads((data / "state.json").read_text())
    state["stale_hours"] = 2.5
    write(data / "state.json", json.dumps(state))
    assert build(data)["state"]["stale_hours"] == 2.5
    state.pop("stale_hours")
    write(data / "state.json", json.dumps(state))
    assert build(data)["state"]["stale_hours"] == 6
    assert build(data)["state"]["updated"] == "2026-12-10T08:00:00Z"        # the page compares this with the clock


def test_runs_file_accepts_a_bare_list_and_computes_since_from_started(data):
    write(data / "runs.json", json.dumps([{"name": "r1", "title": "A title", "started": "2026-12-12T12:00:00+00:00"},
                                          {"name": "r2", "what": "Text", "since": "yesterday", "started": "2026-12-12T12:00:00Z"}]))
    d = build(data)
    r1, r2 = d["running"][0], d["running"][1]
    assert r1["what"] == "A title" and r1["since"].endswith("Dec") and r2["since"] == "yesterday"


def test_a_runs_row_replaces_a_hand_written_row_of_the_same_name(data):
    state = json.loads((data / "state.json").read_text())
    state["running"].append({"name": "search-index", "what": "written by hand", "state": "parked", "since": "", "note": ""})
    write(data / "state.json", json.dumps(state))
    rows = {r["name"]: r for r in build(data)["running"]}
    assert rows["search-index"]["what"] != "written by hand"
    assert [r["name"] for r in build(data)["running"]].count("search-index") == 1


def test_the_file_is_read_again_only_when_it_changes_and_a_new_project_list_re_sorts_everything(data):
    src = start_here.Sources(data_dir=data)
    first = src.build()
    stamp = src.stamp()
    assert src.stamp() == stamp
    assert src.build()["state"] == first["state"]
    write(data / "projects.json", json.dumps({"projects": [{"id": "web"}]}))
    assert src.stamp() != stamp
    d = src.build()
    assert [p["id"] for p in d["projects"]] == ["web", "unsorted"]
    assert all(set(n["projects"]) <= {"web"} for n in d["state"]["needs_you"])


def test_the_reader_never_writes_the_data_files(data):
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in data.iterdir()}
    build(data)
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in data.iterdir()} == before
    assert sorted(before) == sorted(FILES.values())


# ---------------------------------------------------------------- the project list file
def test_projects_file_unknown_missing_and_odd_entries():
    p = projects_mod.Projects([{"id": "a", "label": "Alpha"}, {"id": "b"}, {"id": "a", "label": "dup"}, {"id": "unsorted"},
                               {"id": ""}, {"label": "no id"}, 7, {"id": "c", "label": 3, "repos": ["r-c", 5, ""]}])
    assert p.ids == ["a", "b", "c"] and p.labels == {"a": "Alpha", "b": "b", "c": "c"}
    assert p.clean(["c", "zzz", "a", "a", 3, None]) == ["a", "c"]                 # list order, unknown dropped, no repeats
    assert p.clean("a") == [] and p.clean(None) == []
    assert p.from_labels(["area:b", "status:todo", "area:nope", "area:a", 4]) == ["a", "b"]
    assert p.listing()[-1] == {"id": "unsorted", "label": "Unsorted"}


@pytest.mark.parametrize("repo, expect", [
    ("recipe-api", ["api"]), ("recipe-api/", ["api"]), ("/home/me/work/recipe-web", ["web"]),
    ("/home/me/work/recipe-web/src/deep", ["web"]), ("/home/me/work/other", []), ("recipe-api-old", []),
    ("", []), (None, [])])
def test_a_repo_maps_to_its_project(repo, expect):
    p = projects_mod.load(REPO / "data" / "projects.json")
    assert p.from_repo(repo) == expect


def test_an_empty_project_list_puts_everything_under_unsorted(data):
    write(data / "projects.json", '{"projects": []}')
    d = build(data)
    assert d["projects_note"] and [p["id"] for p in d["projects"]] == ["unsorted"]
    assert all(n["projects"] == [] for n in d["state"]["needs_you"]) and all(i["projects"] == [] for i in d["issues"])


def test_a_bare_list_is_also_a_project_list(data):
    write(data / "projects.json", json.dumps([{"id": "x", "label": "X"}]))
    d = build(data)
    assert [p["id"] for p in d["projects"]] == ["x", "unsorted"] and d["projects_note"] == ""


def test_copying_the_sample_folder_gives_the_same_view(data, tmp_path):
    other = tmp_path / "copy"
    shutil.copytree(data, other)
    a, b = build(data), build(other)
    for d in (a, b):
        for s in d["sources"]:
            s["modified"] = s["read"] = None
    assert a == b
