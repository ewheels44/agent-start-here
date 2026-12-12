"""Grouping and counts. The page sorts the view by project in the browser (app.js, startModel); this file checks the
part the server decides (which projects each item carries) and applies the page's own rule to get the counts:
an item shows under every known project it names, an item with none shows under Unsorted.
The browser check (test_browser.py) checks the numbers the page really draws against the same table."""
import json

import pytest

import start_here

# What the sample data must give: project -> (needs you, to do, running, loose ends, waiting to close)
SAMPLE_COUNTS = {
    "api": (4, 7, 2, 2, 0), "web": (5, 5, 1, 1, 1), "mobile": (4, 4, 1, 1, 1), "infra": (3, 4, 1, 1, 0),
    "docs": (1, 1, 1, 0, 1), "design": (0, 0, 0, 0, 0), "other": (1, 1, 0, 0, 0), "unsorted": (0, 3, 1, 1, 0)}


def group(d):
    """The page's rule: {project: {needs, todo, review, running, loose: [keys]}}."""
    ids = [p["id"] for p in d["projects"]]
    by = {p: {"needs": [], "todo": [], "review": [], "running": [], "loose": []} for p in ids}

    def put(kind, key, projects):
        known = [p for p in projects if p in by] or ["unsorted"]
        for p in known:
            by[p][kind].append(key)
    for i, n in enumerate((d["state"] or {}).get("needs_you", [])):
        put("needs", n["id"] or "n%d" % i, n["projects"])
    for n in d["issues"]:
        put("review" if n["review"] else "todo", n["number"], n["projects"])
    for n in d["running"]:
        put("running", n["name"], n["projects"])
    for n in d["loose"]:
        put("loose", n["id"], n["homes"])
    return by


def counts(by):
    return {p: (len(g["needs"]), len(g["todo"]), len(g["running"]), len(g["loose"]), len(g["review"])) for p, g in by.items()}


@pytest.fixture
def view(data):
    return start_here.Sources(data_dir=data).build()


def test_sample_counts_match_by_project(view):
    assert counts(group(view)) == SAMPLE_COUNTS


def test_the_sidebar_numbers_are_needs_you_and_to_do_and_all_counts_every_item_once(view):
    by = group(view)
    assert len(view["state"]["needs_you"]) == 13                            # the All row: every needs-you item once
    assert sum(1 for i in view["issues"] if not i["review"]) == 21
    assert len({k for g in by.values() for k in g["needs"]}) == 13
    side = {p: (len(g["needs"]), len(g["todo"])) for p, g in by.items()}
    assert side["api"] == (4, 7) and side["design"] == (0, 0)               # a project with nothing is still listed


def test_an_empty_project_is_listed_so_the_page_can_dim_it(view):
    by = group(view)
    empty = [p for p, g in by.items() if not any(g.values())]
    assert empty == ["design"]


def test_two_project_items_show_under_both(view):
    by = group(view)
    assert "N2" in by["web"]["needs"] and "N2" in by["mobile"]["needs"]
    assert 120 in by["web"]["todo"] and 120 in by["api"]["todo"]
    assert "load-test" in by["infra"]["running"] and "load-test" in by["api"]["running"]
    assert "LE-4" in by["infra"]["loose"] and "LE-4" in by["api"]["loose"]       # its own projects list


def test_issues_go_by_their_area_labels_and_status_review_is_waiting_to_close(view):
    by = {i["number"]: i for i in view["issues"]}
    assert by[112]["projects"] == ["api"] and by[112]["status"] == "todo" and not by[112]["review"]
    assert by[120]["projects"] == ["api", "web"]                              # the list's order, not the label order
    assert by[124]["review"] and by[124]["status"] == "review"
    assert by[114]["status"] == "in-progress" and not by[114]["review"]
    assert by[138]["projects"] == ["other"]
    g = group(view)
    assert g["web"]["review"] == [124] and g["mobile"]["review"] == [129] and g["docs"]["review"] == [131]
    assert not any(i in g["unsorted"]["todo"] for i in (124, 129, 131))


def test_issues_with_no_area_or_an_unknown_area_are_unsorted(view):
    by = {i["number"]: i for i in view["issues"]}
    assert by[135]["projects"] == [] and by[136]["projects"] == [] and by[137]["projects"] == []     # area:legal is dropped
    assert sorted(group(view)["unsorted"]["todo"]) == [135, 136, 137]


def test_an_issue_without_a_status_label_is_to_do_with_a_plain_status(data):
    (data / "issues.json").write_text(json.dumps([{"number": 1, "title": "t", "labels": [{"name": "area:web"}]}]))
    d = start_here.Sources(data_dir=data).build()
    assert d["issues"][0]["status"] == "no status label" and not d["issues"][0]["review"]
    assert group(d)["web"]["todo"] == [1]


def test_running_rows_by_projects_then_repo_then_unsorted(view):
    by = {r["name"]: r for r in view["running"]}
    assert by["search-index"]["projects"] == ["api"]                           # from its repo
    assert by["docs-sweep"]["projects"] == ["docs"]
    assert by["dark-colors"]["projects"] == ["web", "mobile"] or by["dark-colors"]["projects"] == ["mobile", "web"]
    assert by["interviews"]["projects"] == []                                  # hand-written, no project
    assert by["load-test"]["projects"] == ["api", "infra"]
    assert group(view)["unsorted"]["running"] == ["interviews"]


def test_a_run_that_names_projects_wins_over_its_repo(data):
    (data / "runs.json").write_text(json.dumps({"runs": [{"name": "r", "repo": "recipe-api", "projects": ["docs"]}]}))
    d = start_here.Sources(data_dir=data).build()
    assert d["running"][0]["projects"] == ["docs"]


def test_loose_ends_by_their_projects_then_their_repo_then_unsorted(view):
    by = {x["id"]: x for x in view["loose"]}
    assert by["LE-1"]["homes"] == ["api"] and by["LE-2"]["homes"] == ["web"] and by["LE-3"]["homes"] == ["mobile"]
    assert by["LE-4"]["homes"] == ["api", "infra"]
    assert by["LE-5"]["homes"] == []                                           # repo "notes" is not on the list
    assert group(view)["unsorted"]["loose"] == ["LE-5"]


def test_needs_you_projects_keep_known_names_in_list_order_and_drop_the_rest(data):
    state = json.loads((data / "state.json").read_text())
    state["needs_you"] = [{"id": "X1", "title": "t", "projects": ["web", "bogus", "api", "web", 5]},
                          {"id": "X2", "title": "t", "projects": ["bogus"]}, {"id": "X3", "title": "t"}]
    (data / "state.json").write_text(json.dumps(state))
    d = start_here.Sources(data_dir=data).build()
    assert [n["projects"] for n in d["state"]["needs_you"]] == [["api", "web"], [], []]
    by = group(d)
    assert by["unsorted"]["needs"] == ["X2", "X3"] and by["api"]["needs"] == ["X1"] and by["web"]["needs"] == ["X1"]


def test_an_item_naming_an_unknown_project_when_the_list_has_changed_is_unsorted(data):
    (data / "projects.json").write_text(json.dumps({"projects": [{"id": "web"}]}))
    d = start_here.Sources(data_dir=data).build()
    by = group(d)
    assert set(by) == {"web", "unsorted"}
    assert by["unsorted"]["needs"] and "N1" in by["unsorted"]["needs"]          # N1 was api only
    assert "N2" in by["web"]["needs"] and "N2" not in by["unsorted"]["needs"]    # web and mobile: web is known
