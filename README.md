# Multi-Agent Dashboard

One history of everything you and your coding agents are working on, across Claude Code and Codex, in
the terminal and in their desktop apps. It looks and works like a web email client.

## Quick start

Tell your agent, on macOS, Linux or Windows:

> Set this up on my machine: https://github.com/ijidak/multi-agent-dashboard. Follow SETUP.md.

It tells you what will change and waits for your yes. [SETUP.md](SETUP.md) also covers updating, backing up, moving to a new
machine, uninstalling, and [what has been tested](SETUP.md#what-has-been-tested).

To do it yourself, you need git and Python 3.9 or later:

```sh
git clone https://github.com/ijidak/multi-agent-dashboard.git ~/git/multi-agent-dashboard
cd ~/git/multi-agent-dashboard
python3 swimlanes.py init        # create your history, in ~/agent-swimlanes
python3 swimlanes.py install     # record every turn in Claude Code and Codex
python3 swimlanes.py doctor      # check it
python3 swimlanes.py open        # see it in your browser
```

On Windows, use `py -3` in place of `python3`. With Codex, [approve the hooks](#codex) once. Before you run `install`, read
[what it changes](#recording-every-turn-automatically).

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

It is designed for macOS, Linux and Windows, with git, Python 3.9 or later and nothing else to install.

[Explore the architecture diagrams](architecture/diagrams/README.md) to see where the data lives,
how a prompt finds its swimlane, and what changes when you finish or reopen one.

## See the dashboard

Build a preview from invented sample data and open it:

```
python3 samples/build_preview.py --open
```

On Windows, use `py -3` in place of `python3`. The page is written to `build/preview.html`, and
`--help` shows more, such as making up a large history.

- **Appearance:** choose **Light** (the default), **Dark** or **System** at the top right. System follows
  your device as it changes. In narrow windows the same buttons show a sun, moon and monitor.
- **Folders:** Active holds unfinished swimlanes and Archived holds finished ones.
- **Expand:** click `>` to see what came next. Shift-click it to open everything beneath.
- **Read:** click a row. The pane below shows every field. Drag the bar above it to resize it.
- **Stay current:** the page loads new data when you come back to its tab. See [Your own dashboard](#your-own-dashboard).
- **Find:** search, filter or sort from the bar at the top. See [Finding something](#finding-something).
- **Copy Details:** the two overlapping squares copy one node as Markdown.
- **Copy Resume Command:** the triangle copies a command that reopens the agent session. See [Resuming a session](#resuming-a-session).
- **Mark Done** and **Reopen:** in Chrome and Edge, the archive box marks a swimlane done, and the curved arrow
  reopens a finished one. See [Marking swimlanes done](#marking-swimlanes-done).
- **Not sure what a button does?** The reading pane has the same buttons with their names.
- **Keyboard:** up and down move, right and left expand and collapse (with Shift, everything beneath),
  Enter opens, Escape closes, `/` goes to the search box.
- **Colors:** blue is you, orange is Claude, green is Codex, purple is any other agent, yellow means
  waiting on you, and pink marks search and filter matches. Indigo highlights the selected folder and row.

The browser remembers your appearance choice for this page whenever it allows local storage. If it
blocks storage, you can still switch modes until the page reloads. An exported copy at a new location
starts in Light. To get these controls on an existing dashboard, run `python3 swimlanes.py upgrade-page`
and refresh the tab.

`starter/swimlanes.html` is the same page with no data. Never commit a copy with real data in it.

### Finding something

Type in the search box. The list keeps every swimlane with a match, opens the way to each matching node
and marks it. Clearing the search puts the list back as it was.

| Type this | To find |
|---|---|
| `goal:checkout page` | Nodes whose goal has both words, in any order |
| `goal:"checkout page"` | Nodes whose goal has exactly that phrase |
| `slow connection` | Nodes with both words anywhere: goal, prompt, work completed, folders, repositories, commits and PRs |
| `21e05da` | The node with that commit |
| `northwind/storefront codex` | Codex's nodes that mention that repository |
| `pull/214` | Nodes with that PR |

- `goal:` works only at the start, and everything after it is the goal text.
- Capital letters and accents don't matter, and part of a word is enough.
- Plain text doesn't search dates. Use the Date filter for those.

**Filter** has every field on a node. Each filter you set appears as a chip that you can click to remove.
A node has to pass all of the filters and the search. Filters about commits have to agree on one commit, so
Branch `main` with Commit pushed `Not yet` finds an unpushed commit on `main`. The same goes for PRs.

**Newest first** sorts by the date each swimlane started. Click it for oldest first.

Search and filters apply to the open folder and stay on when you open the other one.

### Your own dashboard

`swimlanes.py init` makes your own page, with your data inside it. These commands look after it. On Windows,
use `py -3` in place of `python3`.

```sh
python3 swimlanes.py open                  # open it in your default browser
python3 swimlanes.py export ~/Desktop      # save a copy to take to another computer
python3 swimlanes.py upgrade-page          # after a git pull: put the newest design around your data
```

**New data.** Agents write to the file while your tab is open. When you come back to the tab and the page is
over 30 seconds old, it reloads and puts you back where you were: folder, sort, search, filters, expanded
nodes, open node and scroll position. It waits if you are typing or have text selected. The time at the top
right is when the data was last loaded, and the button beside it refreshes at any moment.

**Copies.** `export` takes a folder or a file name. The copy is one file and needs nothing beside it. It holds
every prompt and reply in full, so think before sharing it. It isn't updated afterwards.

**New designs.** `upgrade-page` never changes your swimlanes, and agents can keep recording while it runs. The
page as it was is kept as `swimlanes.backup.html` in the same folder, until the next upgrade.

If `open` picks the wrong browser, name one in the `BROWSER` environment variable.

### Marking swimlanes done

**Mark Done** moves a swimlane to Archived at once, and **Reopen** moves it back. No agent and no server is needed.

- **The first time,** the page asks you to choose its own folder, `~/agent-swimlanes`, and shows the full path to copy.
  Then the browser asks whether the page may save changes there. The page remembers the folder.
- **After the page reloads,** the browser may ask again before your first change, but not for the ones after it. If it
  offers "Allow on every visit", choose that and it stops asking. Chrome treats every HTML file opened from your disk as
  one site, so that choice covers those files too. Skip it if you open HTML files you don't trust.
- **How it is saved:** the page leaves a small file in `~/agent-swimlanes/pending`. The next prompt, reply or command
  that saves puts it in the history. `swimlanes.py list` shows it straight away.
- **Safari and Firefox** don't let a page save to a folder, so they don't show these buttons. Neither does a copy made
  with `export`. There, ask your agent to mark the swimlane done, or run `swimlanes.py done NAME`.

### Linking to a swimlane

The page's address always names the swimlane or node that is open in the reading pane. Bookmark it or copy it, and it
opens there again. Closing the reading pane takes the name off. The folder, search and filters aren't part of the address.

You can also write the address yourself. Add `#` and the name of a swimlane or node to the page's address, and it opens there:

```
file:///Users/sam/agent-swimlanes/swimlanes.html#2026-01-31-09-30-00-fix-the-login-bug
```

- **Each session has its own link:** `~/agent-swimlanes/links/SESSION.html` always opens that session's current
  swimlane. It's written at the session's next prompt, so a session that was idle since you updated has none yet.
- **In a status line,** link to that file. The page's `<title>` is the swimlane's name, to show as the link's text.
- **An old name still works** after a swimlane gets its real goal.

### Resuming a session

**Copy Resume Command** is on every node of a Claude Code or Codex swimlane. Paste what it copies into a terminal and
press Enter:

```sh
cd ~/shop && claude --resume 4f1c0c0b-4ab0-4063-a5ca-a3387c1a8741
cd ~/shop && codex resume 9a2b5ffe-e6ae-4fec-aad7-1c777531578f
```

- **It opens the whole session,** at its latest turn, whichever node you copy it from.
- **Close the session first** if it's still open somewhere else, so that two copies don't carry on separately.
- **It works on the computer the session ran on.** It fails if the folder is gone or the agent has deleted the session. Claude
  Code deletes old ones after `cleanupPeriodDays` in its settings.
- **Sessions from the desktop apps** open in the terminal.
- **On Windows,** paste it into PowerShell, not Command Prompt.
- **Other agents** have no button, because the page doesn't know their command.

## What's here

| Path | What it is |
|---|---|
| [`SETUP.md`](SETUP.md) | Setup instructions, written for an agent to follow |
| [`swimlanes.py`](swimlanes.py) | The command that records and reads the history |
| [`docs/specification.md`](docs/specification.md) | The original specification, in the owner's words |
| [`docs/data-format.md`](docs/data-format.md) | The exact data format |
| [`starter/swimlanes.html`](starter/swimlanes.html) | The dashboard, with no data |
| [`skills/`](skills/) | The skill and the short rule that `install` gives to every agent |
| [`samples/`](samples/) | Invented swimlanes, and a script that builds a preview from them |
| [`tests/`](tests/) | Tests |
| [`architecture/Architecture.md`](architecture/Architecture.md) | How the parts fit together |
| [`architecture/adrs/`](architecture/adrs/) | Design decisions and the reasons for them |
| [`roadmap/roadmap.html`](roadmap/roadmap.html) | The build plan. Download it and open it in a browser |
| [`AGENTS.md`](AGENTS.md) | Rules for agents working on this repo |

The specification mentions Hal, which is the owner's private collection of agent skills. Nothing here
depends on it.

## The command

`swimlanes.py` holds every swimlane and is the only thing that reads or writes the data. It needs
Python 3.9 or later. On Windows, start it with `py -3 swimlanes.py`. On macOS and Linux, use
`python3 swimlanes.py`.

| Command | What it does |
|---|---|
| `init` | Creates the data folder and the page. `--name` sets the name your turns are recorded under |
| `prompt` | Records a prompt from the person. The first one in a session starts a swimlane |
| `update` | Fills in the current prompt: goal, work completed, folders, repositories, commits and PRs |
| `refresh` | Rechecks commits that weren't pushed and PRs that weren't merged |
| `handoff` | Records the agent's final reply |
| `new-lane` | Moves the current prompt into a new swimlane, for an unrelated goal in the same thread |
| `done`, `reopen` | Archives a swimlane, or makes it active again |
| `list`, `show` | Prints swimlanes, or one of them. Add `--json` for JSON |
| `open` | Opens the dashboard in your default browser |
| `export` | Saves a copy that opens on any computer |
| `upgrade-page` | Gives your page the newest design and keeps its data |
| `path` | Prints where the page is |
| `install`, `uninstall` | Starts or stops [recording every turn automatically](#recording-every-turn-automatically), and [tells every agent about the tracker](#telling-every-agent-about-it) |
| `doctor` | Checks the data, the hooks, the skill and the rule |
| `hook` | What the installed hooks run. You don't need it yourself |

One turn, from start to finish:

```sh
python3 swimlanes.py init
echo "Fix the login bug" | python3 swimlanes.py prompt --agent Claude --session 4f1c --surface "Claude Code CLI"
python3 swimlanes.py update --session 4f1c --goal "Fix the login bug" \
  --work "Fixed the expired token check" --commit 1a2b3c4 --reply-goal "Try logging in"
echo "Fixed. Please try it." | python3 swimlanes.py handoff --session 4f1c
python3 swimlanes.py list
```

Every command has examples in its `--help`.

**Long text.** `prompt` and `handoff` read their text from standard input, so quotes and symbols are safe
in any shell. `update --stdin` reads its fields as JSON:

```sh
python3 swimlanes.py update --session 4f1c --stdin < update.json
```

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new()   # Windows PowerShell 5.1 drops other alphabets without this
Get-Content -Raw -Encoding utf8 update.json | py -3 swimlanes.py update --session 4f1c --stdin
```

**Commits and PRs.** An agent gives only a commit's hash or a PR's URL. `update` looks up the full hash,
the repository, the branch, whether the commit is on origin and its PR. For a PR it looks up the branch,
the date and whether it is merged. The repository is added to the node's list too.

```sh
python3 swimlanes.py update --session 4f1c --commit 1a2b3c4 --repo-dir ~/shop --pr https://github.com/acme/shop/pull/7
```

- A commit is looked for in each `--repo-dir`, then each `--dir`, then the current folder.
- PR details come from GitHub's [`gh`](https://cli.github.com) command, which is optional. If it is missing,
  signed out or offline, everything else is saved and a short warning says what is missing.
- Anything you give yourself, such as a branch, is kept.

**Keeping them current.** A commit can be pushed, or a PR merged, after it was recorded. Run this at any
time to catch up:

```sh
python3 swimlanes.py refresh
```

It rechecks only the commits that weren't on origin and the PRs that weren't merged, and only in active
swimlanes. It never runs `git fetch` or changes a repository. If a commit's folder is gone, such as a
removed worktree, it asks GitHub instead. A commit that is already on origin isn't checked again, so if
its PR was opened later, run `update` again with the same hash.

**Many agents at once.** Writers take turns with a lock. If one can't get the lock in three tries of ten
seconds, nothing is saved, and the message says who holds the lock and asks the agent to tell you.

**Credentials.** Text that is clearly an API key, token or private key is saved as `[redacted]`. It won't
catch everything.

**Where the data is.** `~/agent-swimlanes`, or the folder named by the `SWIMLANES_HOME` environment
variable. To try the command without touching your real history, set that to an empty folder.

### Recording every turn automatically

```sh
python3 swimlanes.py init
python3 swimlanes.py install
python3 swimlanes.py doctor
```

This covers Claude Code and Codex, whichever you use on this machine. `--agent claude` or `--agent codex`
picks one. **Codex needs [one more step from you](#codex) before it records anything.**

From then on, every prompt you send and every final reply is recorded, in the terminal and the desktop apps.
Each prompt also gives the agent a short note asking it to add the goal and the work completed.

- **Your settings are safe.** `install` changes `~/.claude/settings.json`, and `hooks.json` and `config.toml` in
  `~/.codex`, after copying each one to `<name>.backup-<date>` in the same folder. Your other hooks and settings
  are kept. Running it again changes nothing, and `uninstall` removes only what it added.
- **Not recorded:** sub-agents, scripts such as `claude -p` and `codex exec`, code reviews that Codex runs,
  background task notices, scheduled prompts, and the prompt that marks a swimlane done.
- **It never blocks you.** If something goes wrong, the turn just isn't recorded, and `doctor` says why.
- **Keep the clone where it is.** The hooks point to it. If you move it, run `install` again from there.
- **Permission:** outside auto mode, Claude Code may ask before Claude runs `swimlanes.py update`. You can
  choose not to be asked again.

It needs Claude Code 2.1.139 or later.

#### Codex

**Approve the hooks once.** Codex ignores a new hook until you trust it, and `install` can't do that for you:

1. In a terminal, start `codex` and type `/hooks`.
2. Press `t` to trust both hooks, `UserPromptSubmit` and `Stop`. Codex also offers this when it starts.
3. Run `python3 swimlanes.py doctor`. It says "You have approved the hooks".

In the desktop app, the same list is in **Settings > Hooks**. If you move the clone and run `install` again, the hooks
change, so Codex asks again.

- **One folder is added to Codex's sandbox, unless you say no.** Codex blocks an agent's commands from writing outside its
  project. The first `install` adds only the swimlane data folder to `writable_roots` in `config.toml`. If you use permission
  profiles (`default_permissions`), it changes nothing there and tells you the line to add.
- **To say no,** use `install --keep-codex-sandbox`, which leaves `config.toml` alone. Every turn is still recorded, but Codex has
  to ask you before it can add goals and completed work. Later installs keep it that way. If you change your mind, use
  `install --open-codex-sandbox`.
- **GitHub details may be missing.** The sandbox has no internet access, so `update` can't ask GitHub about a PR
  there. `swimlanes.py refresh`, in your own terminal, fills in a PR's branch, date and whether it is merged. A
  commit that was already pushed keeps no link to its PR unless the agent gives one with `--pr`.
- **If you set `SWIMLANES_HOME`,** note that Codex runs a background server that keeps the settings it
  started with. After a change, run `codex app-server daemon restart`.

#### What was checked in each app

On macOS, on 2026-12-24, in real sessions. "Not checked" means that nobody has looked at it in that app. It may work.

| Check | Claude Code, terminal | Claude Code, desktop | Codex, terminal | Codex, desktop |
|---|---|---|---|---|
| A prompt starts a swimlane with the right app and folder | Works | Works | Works | Works |
| The reply is recorded for the person | Works | Works | Works | Works |
| The agent sets a goal by itself | 12 of 13 prompts | Works | Works | Works |
| A commit is recorded | Works | Not checked | Works | Not checked |
| An unrelated goal starts a new swimlane | Works | Not checked | Not checked | Not checked |
| Sub-agents add nothing | Works | Not checked | Not checked | Not checked |
| Telling the agent `Mark this swimlane done: NAME` archives it | Works | Not checked | Not checked | Not checked |

Outside the Claude Code terminal, "Works" is based on one session in each app. The automatic tests cover everything here
except an agent setting a goal by itself, with sample input. [What has been tested](SETUP.md#what-has-been-tested) lists the other apps and systems.

### Telling every agent about it

`install` also gives Claude Code and Codex two things, and prints each file it changes:

| | Claude Code | Codex |
|---|---|---|
| The `track-swimlanes` skill, with every detail | `~/.claude/skills/` | `~/.agents/skills/` |
| A rule of about ten lines that points to it | `~/.claude/CLAUDE.md` | `~/.codex/AGENTS.md` |

Agents then write better goals and summaries, record commits and PRs, and can answer "what was I working on?".

- **Your instructions are safe.** The rule goes between two marker lines, and nothing outside them changes. The
  file from before is copied to `CLAUDE.md.backup-<date>` or `AGENTS.md.backup-<date>` in the same folder.
- **Links and imports work.** A linked file stays a link. If your `CLAUDE.md` imports `AGENTS.md`, the rule goes
  only in `AGENTS.md`, so Claude Code doesn't load it twice.
- **After a `git pull`, or if you move the clone,** run `install` again. `doctor` says when something is out of date.
- **An agent you don't use is skipped.** If you start using Codex later, run `install` again.
- **Only the hooks:** add `--hooks-only` to `install`, `uninstall` or `doctor`.
- **To change the wording,** edit the files in `skills/` and run `install`. Edits to the installed copies are lost.

Gemini and OpenCode find the skill in `~/.agents/skills/`. Copy the rule into Gemini's own instructions
yourself, `~/.gemini/GEMINI.md`. These agents have no hook, so the rule tells them to record their own turns.
[ADR 0015](architecture/adrs/0015-installing-the-skill-and-rule.md) has the reasons.

### Running the tests

```sh
python3 -m unittest discover -s tests
```

They use temporary folders, throwaway git repositories and a stand-in for `gh`. They need git, and never
touch your data or the network. `tests/test_setup_guide.py` follows [SETUP.md](SETUP.md) in an empty home folder. GitHub Actions
runs them on macOS, Linux and Windows, with Python 3.9 and the current version.

## Building it

The first version was built from a roadmap of 10 items in 5 waves, for up to 3 agents. Open `roadmap/roadmap.html`, copy an item's
prompt and paste it into its own agent session. The prompts expect a clone at
`~/git/multi-agent-dashboard`.

The page is generated from `roadmap/roadmap.json` by a separate private tool, so changes to the JSON
don't update it automatically.

## Testing the dashboard

```
python3 -m unittest tests/test_dashboard_page.py
node --test tests/dashboard_model.test.mjs
node --test tests/dashboard_browser.test.mjs
node --test tests/live_page.test.mjs
```

The first needs only Python. The others need Node 22 or later, and the last two use the page in a
headless Chrome with a temporary profile. Set `CHROME` if Chrome is in an unusual place. GitHub Actions
runs them all on macOS, Linux and Windows. Node is only for testing; the tracker doesn't use it.

## Privacy

Your swimlane data stays on your machine in `~/agent-swimlanes/`, outside this repo. Prompts can contain
private information, so think before sharing a filled-in dashboard file.

## License

[Apache 2.0](LICENSE)
