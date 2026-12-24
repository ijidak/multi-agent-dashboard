# Multi-Agent Dashboard

One history of everything you and your coding agents are working on, across Claude Code and Codex, in
the terminal and in their desktop apps. It looks and works like a web email client.

> **Status: being built.** The dashboard page works with sample data. There is nothing to install yet.

## The idea

When you work in many agent sessions at once, it's easy to lose track. This project gives each thread
of work a **swimlane**: a tree that starts with your goal and grows with every turn.

- The list of swimlanes reads like an inbox: who, what goal, and when it started.
- Expand a swimlane to see each prompt, each reply and what was completed.
- Click a node to read all of its details in a pane below the list.
- Sort, filter and search. Finished work moves to an Archived folder.
- Everything is **one HTML file** with its data inside. Copy it anywhere and it still opens.
- Agents record their work through a small command and never read the file, so a long history doesn't
  cost more tokens.

It is designed for macOS, Linux and Windows, with Python 3.9 or later and nothing else to install.

## See the dashboard

Build a preview from invented sample data and open it:

```
python3 samples/build_preview.py --open
```

On Windows, use `py -3` in place of `python3`. The page is written to `build/preview.html`, and
`--help` shows more, such as making up a large history.

- **Folders:** Active holds unfinished swimlanes and Archived holds finished ones.
- **Expand:** click `>` to see what came next. Shift-click it to open everything beneath.
- **Read:** click a row. The pane below shows every field. Drag the bar above it to resize it.
- **Copy Details:** copies one node as Markdown.
- **Copy Done Prompt:** copies a prompt to paste into your agent, which marks the swimlane done.
- **Keyboard:** up and down move, right and left expand and collapse (with Shift, everything beneath),
  Enter opens, Escape closes.
- **Colors:** blue is you, orange is Claude, green is Codex, purple is any other agent, and yellow means
  waiting on you.

`starter/swimlanes.html` is the same page with no data. Never commit a copy with real data in it.

## What's here

| Path | What it is |
|---|---|
| [`docs/specification.md`](docs/specification.md) | The original specification, in the owner's words |
| [`docs/data-format.md`](docs/data-format.md) | The exact data format |
| [`starter/swimlanes.html`](starter/swimlanes.html) | The dashboard, with no data |
| [`samples/`](samples/) | Invented swimlanes, and a script that builds a preview from them |
| [`tests/`](tests/) | Tests |
| [`architecture/Architecture.md`](architecture/Architecture.md) | How the parts fit together |
| [`architecture/adrs/`](architecture/adrs/) | Design decisions and the reasons for them |
| [`roadmap/roadmap.html`](roadmap/roadmap.html) | The build plan. Download it and open it in a browser |
| [`AGENTS.md`](AGENTS.md) | Rules for agents working on this repo |

The specification mentions Hal, which is the owner's private collection of agent skills. Nothing here
depends on it.

## Building it

The roadmap has 10 items in 5 waves for up to 3 agents. Open `roadmap/roadmap.html`, copy an item's
prompt and paste it into its own agent session. The prompts expect a clone at
`~/git/multi-agent-dashboard`.

The page is generated from `roadmap/roadmap.json` by a separate private tool, so changes to the JSON
don't update it automatically.

## Testing the dashboard

```
python3 -m unittest tests/test_dashboard_page.py
node --test tests/dashboard_model.test.mjs
node --test tests/dashboard_browser.test.mjs
```

The first needs only Python. The other two need Node 22 or later, and the last one uses the page in a
headless Chrome with a temporary profile. Set `CHROME` if Chrome is in an unusual place. GitHub Actions
runs all three on macOS, Linux and Windows. Node is only for testing; the tracker doesn't use it.

## Setting it up on another machine

This will be covered by `SETUP.md`, written for an agent to follow on macOS, Linux or Windows. It is
one of the roadmap's items.

## Privacy

Your swimlane data stays on your machine in `~/agent-swimlanes/`, outside this repo. Prompts can contain
private information, so think before sharing a filled-in dashboard file.

## License

[Apache 2.0](LICENSE)
