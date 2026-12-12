# agent-start-here

A small page you open first thing in the morning. It lists what is waiting for you, one project at a time.

It is for one person who runs several projects at once, with AI agents doing much of the work. After a few days
there are many open questions: decisions only you can make, tasks in progress, runs that finished and were never
checked, ideas that came up in a chat and were never written down. If all of that sits in one long list, you stop
reading it. This page sorts it by project and shows one project on the screen at a time.

![The All page at 1400 px wide](docs/all-1400.png)

The page only reads files. It never writes them. It updates by itself when a file changes, so there is nothing to
refresh and nothing to republish. The code is the Python standard library and a little plain JavaScript: no Docker, no
database, no build step, nothing fetched from the internet.

The data in this repo is made up (a small recipe app). Replace the files in `data/` with your own.

## Run it

You need Python 3.9 or newer.

    python3 serve.py

Then open <http://127.0.0.1:8765>.

Options:

    python3 serve.py --port 9000              another port (0 picks a free one)
    python3 serve.py --data ~/my-start-data   read another folder of data files
    python3 serve.py --host 0.0.0.0           let other machines on your network open the page
    python3 serve.py --gh-repo owner/name     read open issues from `gh` instead of data/issues.json

Edit any file in `data/` while the page is open and the page changes within a second.

## What the page shows

![One project page at 1400 px wide](docs/project-1400.png)

**Sidebar.** All, then each project from your project list, then Unsorted. Each row shows two counts: Needs you and To
do. A project with nothing in it is dimmed, not hidden. The search box is in the sidebar. On a phone the sidebar
becomes a drop-down above the page.

**All page.**

- Top 3 right now (only if `state.json` has a `top` list)
- a table of counts by project (click a name or a count to open that project)
- Running now, for every project
- Decided: one list, newest first
- the newest lines of the log
- Where things are, and links

**Project page.** Only that project's items:

- Needs you: one line each. Click one for why it matters, my recommendation, and what happens if you wait.
- To do: open issues
- Running
- Loose ends
- Waiting to close (open issues labelled `status:review`; collapsed)

An item that belongs to two projects shows under both, with an "also api" tag naming the other one.

**Search.** The box looks through Needs you, issues (the number works with or without `#`), loose ends, running rows
and Decided. Matches are grouped by kind. Click a match to open its project with that item unfolded.

**Address bar.** `#start` is All and `#start/web` is the web project. An unknown name falls back to All. Reload the
page or send the link and you land on the same project.

**Stale banner.** If `state.json` says it was last updated more than `stale_hours` hours ago, a banner says so. The
sample data is old on purpose, so you see it. Set `updated` to the current time to clear it.

**Missing or broken files.** If a file is missing, empty, not valid JSON or the wrong shape, its section shows a short
note and every other section still shows. The lines at the top of the page say when each file was last read.

![The page at phone width](docs/all-phone.png)

## The data files

All the files are in `data/`. Every one is plain text you can write by hand, by script, or by asking an agent to
keep it up to date.

### `projects.json`: your projects

    {"projects": [
      {"id": "api", "label": "api", "repos": ["recipe-api"]},
      {"id": "other", "label": "Not a repo"}
    ]}

- `id`: the short name every other file uses.
- `label`: what the page shows (defaults to the id).
- `repos`: optional folder names that belong to this project. A loose end or a run that only names its repo
  (`"repo": "recipe-api"`, or a path that ends in that folder) lands under the right project.

The order in the file is the order in the sidebar. Unsorted is always added last. A project name that is not in this
file is dropped, and an item with no known project shows under Unsorted. So you can start with an empty list and sort
things out later.

### `state.json`: what needs you

    {
      "updated": "2026-12-10T08:00:00Z",
      "stale_hours": 6,
      "top": [{"title": "...", "why": "...", "ref": "N4"}],
      "needs_you": [{"id": "N1", "title": "...", "why": "...", "recommend": "...", "wait": "...", "projects": ["api"]}],
      "running": [{"name": "...", "what": "...", "state": "...", "since": "...", "note": "...", "projects": ["infra"]}],
      "infra_note": "one line shown under Running now",
      "decided": [{"date": "2026-12-11", "q": "question", "a": "answer"}],
      "where": [{"group": "Code", "items": [["name", "what it is or an https link"]]}],
      "links": {"name": "text"}
    }

- `updated` and `stale_hours` drive the stale banner (default 6 hours).
- `top`: up to three entries are shown. `ref` is usually the id of a Needs you entry.
- `needs_you`: `projects` is optional. `why`, `recommend` and `wait` are the three paragraphs shown when you open one.
- `running`: rows you write by hand (parked work, your own sessions). A row in `runs.json` with the same name replaces it.
- `decided`: newest first on the page, by `date`. Writing answers here once means nobody asks twice.
- A word that starts with `https://` in `why`, `recommend`, `wait`, `where` or the log becomes an "open page" link.

### `log.md`: one line per event

    2026-12-12 | night job | Reindexed 12,400 recipes | search-index

`date | who | what | where`. The `where` part is optional. Lines that do not start with a year are ignored, so you can
keep a heading. The newest 25 lines are shown.

### `loose_ends.json`: things that came up and were never written down

    {"checkpoints": [{"time": "...", "repo": "...", "note": "..."}],
     "loose_ends": [{"id": "LE-1", "time": "...", "repo": "recipe-api", "source": "session_end",
                     "suggest": "issue", "text": "...", "projects": ["api"], "resolved": null}]}

- Only entries with `"resolved": null` are shown, newest first.
- `projects` is optional. Without it the entry goes by its `repo` (see `repos` in `projects.json`), then to Unsorted.
- `source`: `session_end`, `pre_compact` or `idle`. `suggest`: `issue`, `decided`, `needs_you` or `drop`.
- The newest entry in `checkpoints` is shown as the last checkpoint.

### `runs.json`: runs that are open right now

    {"runs": [{"name": "search-index", "what": "...", "state": "working", "started": "2026-12-12T01:30:00Z",
               "note": "...", "task": "#118", "repo": "recipe-api"}]}

`since` (text) or `started` (a time) says when it began. A run takes its project from `projects`, else from `repo`.
Whatever writes this file should remove a run when it is closed.

### `issues.json`: open issues

The shape `gh issue list --json number,title,labels,url` gives:

    [{"number": 112, "title": "...", "labels": [{"name": "status:todo"}, {"name": "area:api"}]}]

- An `area:<project id>` label puts the issue under that project. Two area labels put it under both. No area label, or
  an unknown one, puts it under Unsorted.
- `status:review` means waiting for you to close it. Everything else is "to do".
- `url` is optional. With a `https://` address the number becomes a link.

To read the issues straight from GitHub instead, install the [GitHub CLI](https://cli.github.com/), log in, and start
the server with `--gh-repo owner/name`. It asks for open issues at most once a minute. If `gh` is missing or fails, the
page shows a short note in place of the list. This is off unless you pass the option.

## Use your own projects

1. Copy `data/` to a new folder, for example `my-data/`.
2. Edit `my-data/projects.json` to list your projects.
3. Empty the other files down to `{"needs_you": []}`, `[]` and so on, or replace them with your own content.
4. Run `python3 serve.py --data my-data`.

Nothing else needs changing: the sidebar, counts, search and address bar all follow the project list.

## What keeps it filled

A page like this is only useful if someone keeps the files current. In my setup that is not left to memory: a hook
reminds the agent to write down open questions as they come up, a backup pass reads finished conversations for loose
ends nobody wrote down, and a checkpoint step sorts them into issues, decisions and needs-you entries. Those parts are
not in this repo. They are in
[agent-guardrails](https://github.com/ewheels44/agent-guardrails): the reminder hook, the backup pass and the
checkpoint.

## Tests

    pip install pytest
    python3 -m pytest -q tests

They cover reading every file (missing, empty, broken, wrong shape), grouping and counts, the server (it starts on a
free port, serves the page, and pushes an update after a file changes) and the optional `gh` source. Two more tests
drive the page in a real browser at a wide window and at phone width. They need Node and a Chrome that is already on
your machine, and they skip themselves if there is none. Set `CHROME_BIN` to point at a browser.

## License

MIT. See `LICENSE`.
