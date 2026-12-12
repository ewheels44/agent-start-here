"""The project list the page groups everything by. It lives in a data file (data/projects.json), so a reader can use
their own projects.

File shape:
    {"projects": [{"id": "api", "label": "api", "repos": ["recipe-api"]}, ...]}

`id` is the short name used in the other files (`projects` lists, `area:<id>` issue labels). `label` is what the page
shows (it defaults to the id). `repos` is optional: folder names that belong to the project, so a loose end or a run
that only names its repo still lands under the right project.

Rules, kept from the original page:
  - A name that is not on the list is dropped. An item with no known project is shown under Unsorted.
  - Unsorted is always last and is not part of the file. The id "unsorted" in the file is ignored.
  - A missing or broken file gives an empty list (everything is Unsorted) and a short note. It never raises.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

UNSORTED = "unsorted"
UNSORTED_LABEL = "Unsorted"


class Projects:
    def __init__(self, rows=None, note: str = ""):
        self.ids = []
        self.labels = {}
        self.repos = {}          # folder name or path -> project id
        self.note = note
        for r in rows if isinstance(rows, list) else []:
            if not isinstance(r, dict):
                continue
            pid = r.get("id")
            if not isinstance(pid, str) or not pid.strip() or pid.strip() == UNSORTED or pid.strip() in self.labels:
                continue
            pid = pid.strip()
            label = r.get("label")
            self.ids.append(pid)
            self.labels[pid] = label.strip() if isinstance(label, str) and label.strip() else pid
            for repo in r.get("repos") if isinstance(r.get("repos"), list) else []:
                if isinstance(repo, str) and repo.strip():
                    self.repos.setdefault(repo.strip().rstrip("/"), pid)

    def clean(self, value) -> list:
        """The names in `value` that are on the list, in the list's order, no repeats. Anything else is dropped."""
        if not isinstance(value, (list, tuple)):
            return []
        got = {v for v in value if isinstance(v, str)}
        return [p for p in self.ids if p in got]

    def from_labels(self, labels) -> list:
        """Projects of an issue from its `area:` labels (label names as strings). [] when it has none."""
        return self.clean([l[5:] for l in labels if isinstance(l, str) and l.startswith("area:")])

    def from_repo(self, repo) -> list:
        """[project] for a repo given as a path (that folder or anything inside it) or as a folder name, else []."""
        path = str(repo or "").strip().rstrip("/")
        while path:
            for key in (path, os.path.basename(path)):
                if key in self.repos:
                    return [self.repos[key]]
            parent = os.path.dirname(path)
            if parent == path or not os.path.isabs(path):
                break
            path = parent
        return []

    def listing(self) -> list:
        """What the page gets: every project in order, then Unsorted."""
        return [{"id": p, "label": self.labels[p]} for p in self.ids] + [{"id": UNSORTED, "label": UNSORTED_LABEL}]


def load(path: Path) -> Projects:
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        return Projects(note="projects.json: file not found, so everything is under Unsorted")
    except (OSError, UnicodeDecodeError):
        return Projects(note="projects.json: file could not be read, so everything is under Unsorted")
    try:
        obj = json.loads(raw)
    except ValueError:
        return Projects(note="projects.json: file is not valid JSON, so everything is under Unsorted")
    rows = obj.get("projects") if isinstance(obj, dict) else obj if isinstance(obj, list) else None
    if not isinstance(rows, list):
        return Projects(note="projects.json: file is JSON but not the expected shape, so everything is under Unsorted")
    return Projects(rows, note="" if rows else "projects.json: no projects listed, so everything is under Unsorted")
