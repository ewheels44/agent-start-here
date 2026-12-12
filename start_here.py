"""The Start here view: what the page shows, read live from the files in one data folder.

Read only: nothing here writes any of the files.

Sources (all under the data folder, see README.md for the fields):
    projects.json      the project list (id, label, optional repos)
    state.json         needs you, top 3, running rows written by hand, decided, where things are, links, updated
    log.md             one line per event: `date | who | what | where`
    loose_ends.json    open loose ends and the last checkpoint
    runs.json          the runs that are open right now
    issues.json        open issues, in the shape `gh issue list --json number,title,labels,url` gives
                       (or `gh` itself, when the server is started with --gh-repo; see watcher.py)

Every source is read with the same rule: a missing file, an empty file, bad JSON or a wrong shape never raises. It
gives a short note in place of that section, and the other sections still show.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import projects as projects_mod

TOP_SHOWN = 3
LOG_SHOWN = 25
SOURCE_FILES = {"projects": "projects.json", "state": "state.json", "log": "log.md", "loose": "loose_ends.json",
                "runs": "runs.json", "issues": "issues.json"}

# Plain labels for the loose end fields.
SOURCE_PLAIN = {"session_end": "session ended", "pre_compact": "before compaction", "idle": "idle"}
SUGGEST_PLAIN = {"issue": "open an issue?", "decided": "record as decided?", "needs_you": "add to Needs you?",
                 "drop": "probably nothing"}


def default_paths(data_dir: Path) -> dict:
    data_dir = Path(data_dir)
    return {k: data_dir / name for k, name in SOURCE_FILES.items()}


def iso_now(clock=None) -> str:
    t = clock() if clock else datetime.now(timezone.utc).timestamp()
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mtime_iso(path: Path):
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except OSError:
        return None


def parse_time(v):
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return t if t.tzinfo else t.astimezone()
    except Exception:
        return None


def newest_first(rows, key="time"):
    floor = datetime.min.replace(tzinfo=timezone.utc)
    return sorted(rows, key=lambda r: parse_time(r.get(key)) or floor, reverse=True)


def read_text(path: Path):
    """(text, status, note). status is ok | missing | empty | unreadable."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return "", "missing", "file not found"
    except (OSError, UnicodeDecodeError):
        return "", "unreadable", "file could not be read"
    if not raw.strip():
        return "", "empty", "file is empty"
    return raw, "ok", ""


def read_json(path: Path):
    """(object, status, note). status is ok | missing | empty | unreadable | bad_json."""
    raw, status, note = read_text(path)
    if status != "ok":
        return None, status, note
    try:
        return json.loads(raw), "ok", ""
    except ValueError:
        return None, "bad_json", "file is not valid JSON"


def _s(v) -> str:
    return "" if v is None else str(v)


def _list(v) -> list:
    return v if isinstance(v, list) else []


def _dicts(v) -> list:
    return [x for x in _list(v) if isinstance(x, dict)]


def read_state(path: Path, projects: projects_mod.Projects):
    """state.json as plain sections. Returns (data dict or None, status, note)."""
    obj, status, note = read_json(path)
    if status != "ok":
        return None, status, note
    if not isinstance(obj, dict):
        return None, "bad_json", "file is JSON but not the expected shape"
    needs = [{"id": _s(n.get("id")), "title": _s(n.get("title")), "why": _s(n.get("why")),
              "recommend": _s(n.get("recommend")), "wait": _s(n.get("wait")),
              "projects": projects.clean(n.get("projects"))} for n in _dicts(obj.get("needs_you"))]
    top = [{"title": _s(t.get("title")), "why": _s(t.get("why")), "ref": _s(t.get("ref"))}
           for t in _dicts(obj.get("top")) if _s(t.get("title")).strip()][:TOP_SHOWN]
    running = [{"name": _s(r.get("name")), "what": _s(r.get("what")), "state": _s(r.get("state")),
                "since": _s(r.get("since")), "note": _s(r.get("note")),
                "projects": projects.clean(r.get("projects"))} for r in _dicts(obj.get("running"))]
    decided = [{"date": _s(d.get("date")), "q": _s(d.get("q")), "a": _s(d.get("a")), "_i": i}
               for i, d in enumerate(_dicts(obj.get("decided")))]
    decided.sort(key=lambda d: (d["date"], d["_i"]), reverse=True)          # newest first, file order for ties
    for d in decided:
        del d["_i"]
    where = []
    for g in _dicts(obj.get("where")):
        items = [[_s(it[0]), _s(it[1])] for it in _list(g.get("items")) if isinstance(it, list) and len(it) >= 2]
        where.append({"group": _s(g.get("group")), "items": items})
    links = obj.get("links") if isinstance(obj.get("links"), dict) else {}
    return {"updated": _s(obj.get("updated")), "stale_hours": obj.get("stale_hours") if isinstance(
        obj.get("stale_hours"), (int, float)) and not isinstance(obj.get("stale_hours"), bool) else 6,
        "needs_you": needs, "top": top, "running": running, "decided": decided,
        "where": where, "links": {_s(k): _s(v) for k, v in links.items()}, "infra_note": _s(obj.get("infra_note"))}, "ok", ""


def read_log(path: Path, shown: int = LOG_SHOWN):
    """The newest lines of log.md: `date | who | what | where`, newest first. Returns (rows or None, status, note)."""
    raw, status, note = read_text(path)
    if status != "ok":
        return None, status, note
    rows = []
    for i, line in enumerate(raw.splitlines()):
        p = [x.strip() for x in line.split("|")]
        if len(p) >= 3 and p[0][:2] == "20":
            p += [""] * (4 - len(p))
            rows.append({"date": p[0], "who": p[1], "what": p[2], "where": p[3], "_i": i})
    rows.sort(key=lambda r: (r["date"], r["_i"]), reverse=True)
    for r in rows:
        del r["_i"]
    return rows[:shown], "ok", "" if rows else "no lines in this file yet"


def read_loose(path: Path, projects: projects_mod.Projects):
    """(last checkpoint dict or None, open loose ends newest first, status, note). Never raises."""
    obj, status, note = read_json(path)
    if status in ("missing", "empty"):
        return None, [], status, "No loose ends file yet"
    if status != "ok" or not isinstance(obj, dict):
        return None, [], "unreadable", "Loose ends file unreadable"
    cps = _dicts(obj.get("checkpoints"))
    last = newest_first(cps)[0] if cps else None
    open_ = [x for x in _dicts(obj.get("loose_ends")) if x.get("resolved") is None]
    loose = [{"id": _s(x.get("id")), "time": _s(x.get("time")), "repo": _s(x.get("repo")),
              "projects": projects.clean(x.get("projects")),
              # where the page lists it: its projects, else its repo's project, else [] (Unsorted)
              "homes": projects.clean(x.get("projects")) or projects.from_repo(x.get("repo")),
              "source": SOURCE_PLAIN.get(x.get("source"), _s(x.get("source"))), "text": _s(x.get("text")),
              "suggest": SUGGEST_PLAIN.get(x.get("suggest"), _s(x.get("suggest")))} for x in newest_first(open_)]
    last_out = ({"time": _s(last.get("time")), "repo": _s(last.get("repo")), "note": _s(last.get("note"))}
                if last else None)
    return last_out, loose, "ok", "" if last else "No checkpoint yet"


def _since(r: dict) -> str:
    if _s(r.get("since")):
        return _s(r.get("since"))
    t = parse_time(r.get("started"))
    return f"{t.astimezone().day} {t.astimezone():%b}" if t else ""


def read_runs(path: Path, projects: projects_mod.Projects):
    """The runs that are open right now. Returns (rows or None, status, note). The file is `{"runs": [...]}` (a bare
    list also works). A row has name, what (or title), state, since (or started), note, task, and projects or repo."""
    obj, status, note = read_json(path)
    if status != "ok":
        return None, status, note
    rows = obj.get("runs") if isinstance(obj, dict) else obj
    if not isinstance(rows, list):
        return None, "bad_json", "file is JSON but not the expected shape"
    out = []
    for r in _dicts(rows):
        name = _s(r.get("name"))
        out.append({"name": name, "what": _s(r.get("what")) or _s(r.get("title")) or f"run {name}",
                    "state": _s(r.get("state")) or "working", "since": _since(r), "note": _s(r.get("note")),
                    "task": _s(r.get("task")), "report": _s(r.get("report")),
                    "projects": projects.clean(r.get("projects")) or projects.from_repo(r.get("repo"))})
    return out, "ok", ""


def merge_running(listed: list, written: list) -> list:
    """The runs from runs.json first, then the hand-written state.json rows, a same-name runs.json row replacing the
    written one."""
    names = {r["name"] for r in listed}
    return listed + [r for r in written if r["name"] not in names]


def read_issues(path: Path):
    """Open issues as a list of dicts. Returns (items or None, status, note)."""
    obj, status, note = read_json(path)
    if status != "ok":
        return None, status, note
    if not isinstance(obj, list):
        return None, "bad_json", "file is JSON but not a list of issues"
    return obj, "ok", ""


def issue_rows(items, projects: projects_mod.Projects) -> list:
    """Open issues for the list: number, title, the status label and the address, newest number first."""
    out = []
    for it in _dicts(items):
        labels = [_s(l.get("name")) if isinstance(l, dict) else _s(l) for l in _list(it.get("labels"))]
        status = next((l for l in labels if l.startswith("status:")), "")
        url = _s(it.get("url"))
        out.append({"number": it.get("number") if isinstance(it.get("number"), int) else 0, "title": _s(it.get("title")),
                    "status": status[7:] if status else "no status label",
                    "projects": projects.from_labels(labels),
                    "review": status == "status:review",
                    "labels": [l for l in labels if not l.startswith("status:")],
                    "url": url if url.startswith("https://") else ""})
    out.sort(key=lambda r: r["number"], reverse=True)
    return out


class Sources:
    """Reads the files when their modification time changes and remembers when it read each one.

    `gh` is optional: an object with `.get()` giving {"ok", "note", "items", "at"} and a `.label`. When it is given,
    open issues come from it and issues.json is not read."""

    def __init__(self, paths: dict = None, clock=None, data_dir: Path = None, gh=None):
        self.paths = dict(default_paths(data_dir) if paths is None else paths)
        self.clock = clock
        self.gh = gh
        self.cache = {}       # id -> (stamp, parsed)
        self.read_at = {}     # id -> iso time of the last read
        self._projects = None

    def stamp(self) -> tuple:
        """A cheap stat call per file; the watcher compares this to the last one."""
        out = []
        for k in SOURCE_FILES:
            try:
                st = self.paths[k].stat()
                out.append((st.st_mtime_ns, st.st_size))
            except (OSError, KeyError):
                out.append(None)
        return tuple(out)

    def _get(self, key, reader):
        try:
            st = self.paths[key].stat()
            stamp = (st.st_mtime_ns, st.st_size)
        except (OSError, KeyError):
            stamp = None
        hit = self.cache.get(key)
        if hit and hit[0] == stamp and stamp is not None:
            return hit[1]
        parsed = reader(self.paths.get(key, Path("missing")))
        self.cache[key] = (stamp, parsed)
        self.read_at[key] = iso_now(self.clock)
        return parsed

    def projects(self) -> projects_mod.Projects:
        """The project list. When the file changed, everything that was sorted by it is read again."""
        p = self._get("projects", projects_mod.load)
        if p is not self._projects:
            self._projects = p
            for k in ("state", "loose", "runs"):
                self.cache.pop(k, None)
        return p

    def build(self) -> dict:
        """The whole view as plain data."""
        proj = self.projects()
        state, s_status, s_note = self._get("state", lambda p: read_state(p, proj))
        log, l_status, l_note = self._get("log", read_log)
        cp, loose, c_status, c_note = self._get("loose", lambda p: read_loose(p, proj))
        runs_rows, r_status, r_note = self._get("runs", lambda p: read_runs(p, proj))
        running = merge_running(runs_rows or [], state["running"] if state else [])
        sources = []
        names = dict(SOURCE_FILES)
        for key, status, note in (("projects", "ok" if not proj.note else "unreadable", proj.note.split(": ", 1)[-1]),
                                  ("state", s_status, s_note), ("log", l_status, l_note),
                                  ("loose", c_status, c_note), ("runs", r_status, r_note)):
            sources.append({"id": key, "name": names[key], "status": status, "note": note,
                            "modified": _mtime_iso(self.paths[key]), "read": self.read_at.get(key)})
        if self.gh is not None:
            gh = self.gh.get()
            issues_items, i_status, i_note = (gh.get("items") if gh.get("ok") else None), "ok" if gh.get("ok") else "unavailable", _s(gh.get("note"))
            sources.append({"id": "issues", "name": "GitHub issues (" + self.gh.label + ")", "status": i_status,
                            "note": i_note, "modified": None, "read": gh.get("at")})
            issues_label = self.gh.label
        else:
            issues_items, i_status, i_note = self._get("issues", read_issues)
            sources.append({"id": "issues", "name": names["issues"], "status": i_status, "note": i_note,
                            "modified": _mtime_iso(self.paths["issues"]), "read": self.read_at.get("issues")})
            issues_label = names["issues"]
        issues = issue_rows(issues_items, proj) if i_status == "ok" else []
        return {
            "sources": sources,
            "running": running,                               # runs.json first, then the hand-written rows
            "runs_note": ("runs.json: " + r_note) if r_status != "ok" else "",
            "state": state,                                   # None when state.json could not be read
            "state_note": ("state.json: " + s_note) if s_status != "ok" else "",
            "log": log or [],
            "log_note": ("log.md: " + l_note) if l_status != "ok" or not log else "",
            "loose": loose,
            "loose_note": c_note if (c_status != "ok" or not loose) else "",
            "checkpoint": cp,
            "issues": issues,
            "projects": proj.listing(),
            "projects_note": proj.note,
            "issues_label": issues_label,
            "issues_note": "" if i_status == "ok" else "Open issues could not be read (" + (i_note or i_status) + ").",
        }
