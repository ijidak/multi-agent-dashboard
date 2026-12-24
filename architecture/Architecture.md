# Architecture

**Status:** being built. The dashboard page exists; see the roadmap for the rest. The build plan is in [`../roadmap/`](../roadmap/).

## The parts

```
 Claude Code (CLI, desktop)      Codex (CLI, desktop)      other agents
        |  hooks                       |  hooks                 |  run the command themselves
        +---------------+--------------+------------------------+
                        v
                  swimlanes.py          every read and write goes through here
                        |  write lock, then atomic replace
                        v
        ~/agent-swimlanes/swimlanes.html      the page and its data, in one file
                        |
                        v
                   any web browser
```

| Path in the repo | What it will be |
|---|---|
| `swimlanes.py` | The command. Python 3.9+, standard library only |
| `starter/swimlanes.html` | The starting page with no data. Also the template for upgrades |
| `samples/` | Invented swimlanes and `build_preview.py`, which puts them in a copy of the page |
| `skills/track-swimlanes/` | The skill that teaches agents to use the tracker |
| `SETUP.md` | Setup instructions written for an agent on a new machine |
| `tests/` | Tests, run on macOS, Linux and Windows by GitHub Actions |

## What happens in a turn

1. The human sends a prompt. A hook records a node for the agent, then gives the agent a short note
   containing the exact update command.
2. The agent works. Before its final reply it runs `swimlanes update` once with the goal, what was
   completed, and any commits or PRs.
3. The agent finishes. A hook records its final reply as a node for the human.

Hooks capture the turn, so nothing is lost when an agent forgets step 2. The node only keeps its
provisional goal.

## The dashboard page

`starter/swimlanes.html` holds, in this order, the styles, the empty layout, the two data tags and two
scripts:

| Script | What it does |
|---|---|
| `swimlane-model` | Reads the data, works out each tree and whose turn it is, writes the copied text and reads Markdown. It never touches the page, so tests run it in Node |
| `swimlane-app` | Draws the folders, list and reading pane, and handles the mouse and keyboard |

One `state` object holds the folder, expanded nodes, current row and open node. `shownLanes()` decides
which swimlanes appear and in what order. Only expanded nodes have rows. A line of data that can't be
read is counted in a notice and doesn't stop the others. [ADR 0007](adrs/0007-dashboard-layout-and-colors.md)
covers the layout, colors and safety rules.

## Token cost

An agent never reads the HTML file. It runs a short command and gets a short answer, so the cost of
a turn doesn't grow with the history.

## Portability

| | macOS | Linux | Windows |
|---|---|---|---|
| Data folder | `~/agent-swimlanes` | `~/agent-swimlanes` | `%USERPROFILE%\agent-swimlanes` |
| File lock | `fcntl.flock` | `fcntl.flock` | `msvcrt.locking` |
| Python | `/usr/bin/python3` or newer | `python3` | `py -3` or `python` |
| Private folder | mode 700 | mode 700 | the user profile's own permissions |

- `install` writes hooks with absolute paths to the interpreter and to this clone, because desktop
  apps start hooks with a minimal PATH. `doctor` reports a path that has stopped working.
- On Windows, replacing a file can fail briefly while another program has it open, so the writer retries.
- The dashboard needs only a browser. The file can be copied anywhere and opened.
- Every machine keeps its own history. There is no sync between machines.

## Privacy

Prompts can contain private text. The data stays outside every repo, and obvious credentials are
replaced before saving. That is a safety net, not a guarantee: treat `swimlanes.html` as private and
think before sharing a filled-in copy.

## Decisions

See [`adrs/`](adrs/).
