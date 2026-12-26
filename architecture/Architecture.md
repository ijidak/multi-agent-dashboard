# Architecture

## The parts

Agents use `swimlanes.py` to change the history. The browser opens the same HTML file from disk and
renders its embedded data. [All six diagrams](diagrams/README.md) are available as standalone SVGs.

![Agent hooks and direct commands feed the Python writer. It maintains the private HTML file that runs the model, app and theme in the browser.](diagrams/01-system-map.svg)

| Path in the repo | What it is |
|---|---|
| `swimlanes.py` | The command. Python 3.9+, standard library only |
| `starter/swimlanes.html` | The starting page with no data. Also the template for upgrades |
| `samples/` | Invented swimlanes and `build_preview.py`, which puts them in a copy of the page |
| `skills/track-swimlanes/` | The skill that teaches agents to use the tracker |
| `skills/global-rule.md` | The short rule for agents' global instructions. It points to the skill |
| `SETUP.md` | Setup instructions written for an agent on a new machine. The tests run its commands ([ADR 0016](adrs/0016-the-setup-guide-is-a-test.md)) |
| `tests/` | Tests, run on macOS, Linux and Windows by GitHub Actions |

## What happens in a turn

Follow [how a prompt finds its swimlane](diagrams/02-registration.svg) and
[how the agent records its work and reply](diagrams/03-turn-updates.svg).

1. The human sends a prompt. A hook records a node for the agent, then gives the agent a short note
   containing the exact update command.
2. The agent works. Before its final reply it runs `swimlanes.py update` once with the goal, what was
   completed, and any commit hashes or PR URLs. The command looks up the rest with git and gh.
3. The agent finishes. A hook records its final reply as a node for the human.

If the agent skips step 2, the hooks still capture the prompt and final reply. The prompt keeps its
provisional goal and lacks the details the agent would have supplied.

## Which swimlane changes

`prompt`, `update` and `handoff` use the session ID and event time. `Store.current_lane()` looks for
the newest lane listing that session when the event happened. An ordinary prompt starts a new lane if
there is no match or the latest match is done. For a different goal in the same thread, `new-lane`
moves the current prompt and its descendants together. See the [before and after example](diagrams/06-split-example.svg).

`done` and `reopen` take the swimlane name, so they can target an older lane. The folder predicates
in `swimlane-app` use the saved status on reload. [Marking a swimlane done archives it](diagrams/04-archive-and-reopen.svg)
shows the clipboard, hook and command steps.

## The dashboard page

`starter/swimlanes.html` holds the entire dashboard. The theme script runs before the styles and layout.
The model and app scripts run after the two data tags.

| Script | What it does |
|---|---|
| `swimlane-theme` | Applies Light, Dark or the current system appearance before the history loads. Wires up the appearance buttons once the page is ready |
| `swimlane-model` | Reads the data, works out each tree and whose turn it is, matches searches and filters, writes the copied text and reads Markdown. It never touches the page, so tests run it in Node |
| `swimlane-app` | Draws the folders, list and reading pane, and handles the mouse and keyboard |

One `state` object holds the folder, expanded nodes, current row and open node. `shownLanes()` decides
which swimlanes appear and in what order. Only expanded nodes have rows, and a long list draws its first
500 and adds more as you scroll.

A search or filter goes through `refresh()`: `Model.findMatches` finds the matching nodes in the open folder,
`Model.waysTo` works out what to expand, and the list is drawn again. What was expanded before is kept in
`state.before` and put back afterwards. To add a filter, add a line to `FILTERS` and its rule to
`filterTest`. [ADR 0010](adrs/0010-search-and-filters.md) has the matching rules.

Reloading is at the end of the script. `savePlace()` runs as the page goes away and `restorePlace()` when it
opens. Anything new in `state` that a person would miss after a reload belongs in both. `comeBack()`,
`whenCalm()` and `busy()` decide when to reload. [ADR 0012](adrs/0012-keeping-an-open-page-current.md) has
the rules.

A line of data that can't be read is counted in a notice and doesn't stop the others.

`resumeCommand()` builds the command that reopens a node's session
([ADR 0020](adrs/0020-copying-a-resume-command.md)).

[ADR 0007](adrs/0007-dashboard-layout-and-colors.md) covers the original layout, colors and safety rules.
[ADR 0017](adrs/0017-dashboard-themes.md) describes the current layout and how the browser remembers
appearance separately from the tab's place and the history. When changing colors, update both sets of
CSS variables and the contrast pairs in `tests/dashboard_browser.test.mjs`.

## What happens in a write

[What happens when two agents write at once](diagrams/05-concurrent-writes.svg) follows a hook event
that has to wait for the next writer.

1. Lock `swimlanes.lock`, trying three times for up to ten seconds each. A hook uses `quick=True`. It waits
   about two seconds, then leaves its change in `pending/`.
2. Read the page and apply anything in `pending/`, oldest first. A change that can't be applied is
   renamed to `.failed` and kept.
3. Make the change in memory. Only the swimlanes it needs are parsed; the other lines are copied as
   they are.
4. Write a temporary file, swap it in with `os.replace`, delete the applied pending files and unlock.

Mark Done and Reopen on the page leave their change in `pending/` too, so they never touch the page file or the
lock ([ADR 0018](adrs/0018-marking-done-on-the-page.md)).

A process that dies at any point leaves either the old page or the new one, never part of one. If it
dies before deleting a pending file, applying that file again changes nothing. Reading takes no lock.

A change carries the time it happened. A reply held up behind the next prompt is therefore put before
that prompt, where it belongs.

Besides the files in [`docs/data-format.md`](../docs/data-format.md), the data folder holds
`session-notes.json`, which remembers facts about a turn in progress
([ADR 0008](adrs/0008-session-notes.md)), `swimlanes.backup.html`, the page as it was before the last
`upgrade-page`, and `links/`, with a small page for each session that opens its swimlane
([ADR 0021](adrs/0021-links-to-a-swimlane.md)). `Store.save()` updates it, and `followLink()` in the page reads the address.
`showAddress()` keeps the address naming the open node ([ADR 0022](adrs/0022-the-address-names-the-open-node.md)).

## Speed

Measured on 2026-12-24 on an Apple silicon Mac, with 500 swimlanes of 40 nodes and prompts and replies
averaging 1,600 characters, which makes a file of 51 MB:

| | Target | Measured |
|---|---|---|
| Page ready to use | 2 s | 0.3 s |
| One write | 1 s | 0.35 s |

The tests check both with a similar history.

## The hooks

`install` adds two entries to an agent's settings. Each one runs `swimlane_hook()` in `swimlanes.py`:

| Event | What the hook does |
|---|---|
| `UserPromptSubmit` | Records the prompt, then gives the agent the exact `update` command in under 80 words |
| `Stop` | Records the agent's last message as the reply |

A hook always succeeds. It writes problems to `hook-problems.log` in the data folder, without any prompt
text, and `doctor` reports them. [ADR 0011](adrs/0011-how-the-hooks-work.md) says what is skipped and why, and
[ADR 0014](adrs/0014-recording-codex.md) what is different for Codex.

To add an agent, write a class like `ClaudeCode` or `Codex` and add it to `HOOK_AGENTS` and `agent_folder()`. The
class says where the settings are, which app a session runs in, where it started, what the person typed, when a
reply happened, and how a hook is written and started. `plan_extra()` and `check_extra()` cover anything else the
hooks need, such as Codex's `config.toml`. That change is made only by the first install, and only if the person didn't
say no. `install`, `uninstall`, `doctor` and the recording are shared.

## The skill and the rule

`install` also gives each agent the skill and the rule. `guide_changes()` works out every file to write and
raises `Problem` if something is in the way, and `change_guide()` writes them. `doctor` calls the first one
only: if there is anything to change, something is out of date.

In the repo, both files have `{{swimlanes}}` where the command goes. `install` puts in the real paths.
`loaded_files()` follows links and imports, so an agent never loads the rule twice.
[ADR 0015](adrs/0015-installing-the-skill-and-rule.md) has the reasons.

To add an agent, add it to `GUIDED_AGENTS`, `agent_folder()`, `skill_path()` and `instructions_path()`.

`tests/test_skill.py` runs every command in the skill and the rule in a real shell, so a new example has to work.

## Adding to swimlanes.py

The file is divided into sections, listed at the top. A command is one function with `@command` above
it, and a kind of write is one function with `@change`. Nothing else has to be registered, so separate
features can be added without touching the same lines.

- `submit("kind", ...)` makes one change safely. Hooks pass `quick=True`.
- `open_store("name")` holds the lock while the caller changes the store, then saves it.
- `read_store()` is for looking only.
- `fill_page(page, settings, lines)` puts data into any page that has the two data tags.
- Raise `Problem` for anything the agent or person should be told.

`GitHub`, `complete_commit` and `complete_pr` look up commits and PRs
([ADR 0009](adrs/0009-looking-up-commits-and-prs.md)).

Do slow work, such as network calls, before calling `submit` or `open_store`.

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
