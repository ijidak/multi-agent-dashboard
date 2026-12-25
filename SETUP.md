# Set up the swimlane tracker

**You are an agent, and a person asked you to set this up on their machine.** Read as far as the end of step 6, then follow
the steps in order. Read the later sections only when a step or the person's request leads there. It works on macOS,
Linux and Windows.

The tracker keeps one history of everything the person and their agents work on, in Claude Code and Codex. Small
programs called hooks record each prompt and each final reply. The history is one HTML file on this machine, which
looks like a web email client.

## Rules for you

- **Change nothing until the person says yes** in [step 2](#2-tell-the-person-and-get-a-yes). Step 1 only looks. If
  you can't ask them, stop after step 1 and report what you found.
- **Never approve the Codex hooks yourself**, and never add or edit `[hooks.state]` in Codex's `config.toml`. Only the
  person decides that. See [step 5](#5-the-person-approves-the-codex-hooks).
- **Never open or edit `swimlanes.html`.** Use the commands.
- **If your own sandbox blocks a command,** ask the person to allow that command. Don't work around it.
- **If something goes wrong,** look in [Common problems](#common-problems), then tell the person. Don't guess.

**How the commands are written.** Use the `sh` ones on macOS and Linux, and the `powershell` ones on Windows. In Git Bash
on Windows, use the `sh` ones with `py -3` in place of `python3`. Each command works on its own, from any folder. If the
person wants the clone somewhere other than `git/multi-agent-dashboard` in their home folder, change the path in every
command.

## 1. Look, without changing anything

```sh
git --version
python3 --version
git config user.name || echo "git has no name"
ls -ld ~/git/multi-agent-dashboard ~/agent-swimlanes ~/.claude ~/.codex ~/.agents 2>/dev/null || true
ls -ld ~/.claude/settings.json ~/.claude/CLAUDE.md ~/.claude/skills ~/.agents/skills 2>/dev/null || true
ls -ld ~/.codex/hooks.json ~/.codex/config.toml ~/.codex/AGENTS.md ~/.codex/AGENTS.override.md 2>/dev/null || true
env | grep -E '^(CLAUDE_CONFIG_DIR|CODEX_HOME|SWIMLANES_HOME)=' || echo "no variables set"
```

```powershell
git --version
py -3 --version
git config user.name
$places = 'git\multi-agent-dashboard', 'agent-swimlanes', '.claude', '.codex', '.agents', '.claude\settings.json', '.claude\CLAUDE.md', '.claude\skills', '.agents\skills', '.codex\hooks.json', '.codex\config.toml', '.codex\AGENTS.md', '.codex\AGENTS.override.md'
$places | ForEach-Object { Get-Item "$env:USERPROFILE\$_" -Force -ErrorAction SilentlyContinue } | Format-List FullName, LinkType, Target
Get-ChildItem Env: | Where-Object Name -in 'CLAUDE_CONFIG_DIR', 'CODEX_HOME', 'SWIMLANES_HOME'
```

A file or folder that isn't listed doesn't exist yet, which is normal. On a Mac without Apple's developer tools, `git` or
`python3` may open a window that offers to install them. Tell the person what it is.

Work out:

- **Is anything missing?** You need git, and Python 3.9 or later. On Windows, if `py` isn't found but `python --version` shows
  3.9 or later, use `python` in place of `py -3` everywhere.
- **Which agents are used here?** `.claude` means Claude Code, and `.codex` means Codex. Check with `claude --version` and
  `codex --version`. If a folder is there but the command isn't, ask the person in step 2 whether they use that agent, because they
  may have only the desktop app. If they don't, read [Which agents are used](#which-agents-are-used). If neither folder is there,
  read [Neither](#neither).
- **Is Claude Code recent enough?** It has to be 2.1.139 or later. If it's older, ask the person to update it first.
- **Is it already set up?** If the clone and `agent-swimlanes` are both there, go to [Update](#update) instead. If only
  `agent-swimlanes` is there, it holds a history. Setup keeps it.
- **Is any of these a link?** `ls` shows a link as `file -> real file`. PowerShell shows it under `Target`. Setup keeps the
  link and changes the real file.
- **If one is a link, is the real file in a git repository?** Check with `git -C FOLDER status`, where `FOLDER` is the folder of the
  real file, not of the link. Many people keep their global instructions in one.
- **Is one of the three variables set?** Then that folder is used in place of `.claude`, `.codex` or `agent-swimlanes`.

## 2. Tell the person and get a yes

These are all the changes. Leave out the rows for an agent that isn't used here. A file that doesn't exist yet is created.

| | File, in the home folder | Change |
|---|---|---|
| Always | `git/multi-agent-dashboard/` | New: a copy of the project, called the clone. The hooks run from it, so it has to stay there |
| Always | `agent-swimlanes/` | New: the history |
| Claude Code | `.claude/settings.json` | Two hooks, which record each prompt and final reply. They also add a short note to each prompt, asking the agent to record its goal and finished work |
| Claude Code | `.claude/skills/track-swimlanes/` | New: a skill that explains the tracker |
| Claude Code | `.claude/CLAUDE.md` | The rule: about 12 lines that tell Claude about the tracker. If this file imports `AGENTS.md`, they go only there |
| Codex | `.codex/hooks.json` | The same two hooks |
| Codex | `.codex/config.toml` | One folder, `agent-swimlanes`, added to the places Codex's sandbox can write to. **Optional** |
| Codex | `.codex/AGENTS.md` | The same rule. If `AGENTS.override.md` is in use, it goes there |
| Codex | `.agents/skills/track-swimlanes/` | New: the same skill. Gemini and OpenCode read it too |

Send the person a message like this, with your findings filled in, and **wait for the answer**:

> I can set up the swimlane tracker. It keeps a history of your work with Claude Code and Codex, which you open in your
> browser. **It saves every prompt and final reply in full, in a file on this machine.** It doesn't upload them. It removes text
> that is clearly a password or key, but it won't catch everything. It also adds a short note to each prompt, asking the agent
> to record its goal and what it finished.
>
> Setup will create these folders and files: …
> The program's folder has to stay where it is, because the hooks run from it.
>
> It will change these files: …
> Each one is copied first, to `<name>.backup-<date>` beside it. Your other settings stay as they are.
>
> *(If a file is a link)* `~/.codex/AGENTS.md` is a link to `~/notes/AGENTS.md`, in a git repository. The change is made in
> that file, so you may want to commit it there. I won't commit it. The backup goes beside the link, not in the repository.
>
> *(If Codex is used)* **One change loosens a safety setting, and you can say no to it.** Codex runs commands in a sandbox
> that can write only to your project. Setup would let it write to `~/agent-swimlanes` as well. Without this, your turns
> are still recorded, but Codex has to ask you before it can add goals and completed work.
> Codex also needs you to approve the hooks yourself afterwards. I'll show you how.
>
> *(If git or Python is missing)* I also need to install …, with this command: …
>
> *(If you couldn't tell)* Do you use Codex on this machine? If not, I'll leave out its files.
>
> 1. Shall I go ahead with all of this?
> 2. *(If Codex is used)* Is the sandbox change all right?
> 3. What name should your turns have in the history? I'd use …

For the name, suggest the first word of git's `user.name`. If git has none, just ask.

- **A clear yes to 1:** go on.
- **No to 2:** go on, and use `--keep-codex-sandbox` in [step 4](#4-set-it-up). If they don't answer 2, treat it as a no.
- **Yes to some files only:** `--agent claude` or `--agent codex` sets up one agent. `--hooks-only` leaves out the skill
  and the rule. If that doesn't cover it, ask.
- **Anything else:** stop.

## 3. Get git and Python

Skip this if step 1 found both. Installing programs needs the person's yes, and some of these commands ask for their
password, so they may have to run them.

| System | Command |
|---|---|
| macOS | `xcode-select --install`. It opens a window for the person to accept, and gives both |
| Ubuntu, Debian | `sudo apt install git python3` |
| Fedora | `sudo dnf install git python3` |
| Windows | `winget install --id Git.Git -e` and `winget install --id Python.Python.3.14 -e` |

On other systems, use their own package manager. On Windows, open a new terminal afterwards, so that it finds them. Then
check the versions again. Nothing else is needed: the tracker uses no packages.

`gh`, GitHub's command, is optional. With it, the history also shows a PR's branch and whether it is merged.

## 4. Set it up

**Get the clone.** If the folder is already there, check that it is this project and go on.

```sh
git clone https://github.com/ijidak/multi-agent-dashboard.git ~/git/multi-agent-dashboard
```

```powershell
git clone https://github.com/ijidak/multi-agent-dashboard.git "$env:USERPROFILE\git\multi-agent-dashboard"
```

**Create the history.** Put the person's name in place of `Sam`. A history that is already there is kept.

```sh
python3 ~/git/multi-agent-dashboard/swimlanes.py init --name "Sam"
```

```powershell
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" init --name "Sam"
```

**Install.** If the person said no to the sandbox change, add `--keep-codex-sandbox`.

```sh
python3 ~/git/multi-agent-dashboard/swimlanes.py install
```

```powershell
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" install
```

It prints each file it changes. An agent without a folder here is skipped, and nothing is added for it.

**Check.**

```sh
python3 ~/git/multi-agent-dashboard/swimlanes.py doctor
```

```powershell
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" doctor
```

- **Without Codex,** it ends with "Everything works."
- **With Codex,** expect exactly one `PROBLEM` for now: "Nothing is recorded until you approve the hooks". That is step 5. `doctor`
  exits with code 1 whenever it finds a problem, so it does here too.
- **A line that starts with `-`** is information. After `--keep-codex-sandbox`, one of them says "Optional".
- **Any other `PROBLEM`** says what to do. See also [Common problems](#common-problems).

## 5. The person approves the Codex hooks

Skip this if Codex isn't used. Codex ignores new hooks until a person trusts them. **Don't do this for them.** You can send
this together with the message in step 6. If they use Codex in the terminal, tell them:

> 1. In a new terminal, start `codex` and type `/hooks`.
> 2. Look at the two new hooks, `UserPromptSubmit` and `Stop`. Each command contains `swimlane_hook` and
>    `git/multi-agent-dashboard`.
> 3. If you're happy with them, press `t` to trust both.

If they have only the desktop app, tell them the steps below. On macOS, Codex may be inside the ChatGPT app. Only its Codex
sessions are recorded, not ordinary ChatGPT chats.

> 1. In the Codex app, open **Settings > Hooks**.
> 2. Look at the two new hooks, `UserPromptSubmit` and `Stop`. Each command contains `swimlane_hook` and
>    `git/multi-agent-dashboard`.
> 3. If you're happy with them, trust both. This project hasn't tried this screen itself, so tell me if it looks
>    different.

When they say it's done, run `doctor` again. It should say "You have approved the hooks" and "Everything works." If they
decide not to, leave it. Claude Code is recorded either way.

## 6. Try it

Tell the person, naming each agent that was set up:

> Please start a **new** session in Claude Code, send any short prompt and wait for the reply. Then do the same in Codex.
> Tell me when you're done.

Then run:

```sh
python3 ~/git/multi-agent-dashboard/swimlanes.py list
```

```powershell
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" list
```

There should be one swimlane from each agent. `show NAME`, with a name from the list, says which agent it was. Open the history in their browser:

```sh
python3 ~/git/multi-agent-dashboard/swimlanes.py open
```

```powershell
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" open
```

Finish by telling them:

- what you changed, and where the backups are;
- which files are in a git repository, so that they can commit them there if they want to;
- that they open the history with the command above, or by bookmarking the page;
- that sessions which were already open may need a restart before they are recorded;
- how to [back up](#back-up) the history, because nothing does that automatically;
- anything that is left to do, or that didn't work.

## Which agents are used

`install` sets up each agent that has a folder on this machine.

### Only Claude Code

Follow the steps and skip step 5. If a `.codex` folder is there but Codex isn't used, add `--agent claude` to `install` and
`doctor`.

### Only Codex

Follow the steps, including step 5. If a `.claude` folder is there but Claude Code isn't used, add `--agent codex` to
`install` and `doctor`.

### Neither

Do steps 1 to 4, but skip `install`, which would change nothing. Then [connect the agent](#connect-another-agent) that they do
use. If they start using Claude Code or Codex later, run `install` then.

## Connect another agent

This is for an agent without hooks, such as Gemini or OpenCode. It records its own turns with three commands. It has to
find the skill, and it needs a few lines in its global instructions. If the agent doesn't seem to be installed, ask the person
first. Tell them which files you will change, and get a yes.

**1. The skill.** If Codex is set up, Gemini CLI and OpenCode already find it in `.agents/skills`, so **don't make a copy**. OpenCode
also finds Claude Code's. Otherwise, copy `skills/track-swimlanes/SKILL.md` from the clone:

| Agent | Skill, in the home folder | Global instructions |
|---|---|---|
| Gemini CLI | `.gemini/skills/track-swimlanes/SKILL.md` | `.gemini/GEMINI.md` |
| OpenCode | `.config/opencode/skills/track-swimlanes/SKILL.md` | `.config/opencode/AGENTS.md` |
| Another agent | Its own skills folder | Its own global instructions |

In the copy:

- Replace every `{{swimlanes}}` with the command, using full paths, such as
  `python3 /home/sam/git/multi-agent-dashboard/swimlanes.py`.
- Delete the line that starts with `<!-- Installed by swimlanes.py install`. `install` doesn't look after this copy.
- If the agent uses another format, keep the text and change only the part between the `---` lines at the top. If it has no
  skills, save the text as a file and give its path in the instructions below.

If a program shares Codex's or Claude Code's copy and that agent is uninstalled later, it needs a copy of its own then.

**2. The instructions.** Make a copy of the agent's global instructions if the file exists. Then add the text of
`skills/global-rule.md` to it, with every `{{swimlanes}}` replaced by the command with full paths, as above. Put
`<!-- swimlane tracker: begin -->` before it and `<!-- swimlane tracker: end -->` after it, so that it's easy to find.
If OpenCode has no `AGENTS.md` of its own, it reads Claude Code's `CLAUDE.md`, which has the text already.

**3. Try the commands.** You can run these yourself, with invented text, to see that they work. They are what the other agent
does in each turn. `SESSION` is a name that it makes up when a thread starts, such as
`gemini-20260131-0930-k3f9`, and keeps until the thread ends.

At the start of a turn, it records the prompt word for word. At the end, it adds what was done and then records its reply:

```sh
python3 ~/git/multi-agent-dashboard/swimlanes.py prompt --agent Gemini --session SESSION --surface "Gemini CLI" <<'END_OF_TEXT'
Fix the login bug
END_OF_TEXT
python3 ~/git/multi-agent-dashboard/swimlanes.py update --session SESSION --goal "Fix the login bug" --work "Fixed the expired token check" --reply-goal "Try logging in"
python3 ~/git/multi-agent-dashboard/swimlanes.py handoff --session SESSION <<'END_OF_TEXT'
Fixed. Please try logging in.
END_OF_TEXT
```

```powershell
$OutputEncoding = [System.Text.UTF8Encoding]::new()
@'
Fix the login bug
'@ | py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" prompt --agent Gemini --session SESSION --surface "Gemini CLI"
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" update --session SESSION --goal "Fix the login bug" --work "Fixed the expired token check" --reply-goal "Try logging in"
@'
Fixed. Please try logging in.
'@ | py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" handoff --session SESSION
```

`list` then shows the swimlane and its name. `done NAME` moves your test to Archived.

**4. Try the agent.** Ask the person to send a prompt in a new session of that agent, and check with `list`. It hasn't been tried
with the real Gemini or OpenCode, so say so.

**An agent with hooks of its own** can be recorded automatically. That needs a small addition to `swimlanes.py`. See "The
hooks" in [Architecture.md](architecture/Architecture.md#the-hooks).

## Set it up by hand

Use this only if `install` fails, for example because it doesn't understand a settings file. It says why, and changes
nothing until all of its checks pass. The person's yes and their right to say no are the same as above.

**1. Make the hook entries.** This writes them to a new folder and leaves the real settings alone:

```sh
python3 ~/git/multi-agent-dashboard/swimlanes.py install --hooks-only --agent claude --settings ~/swimlanes-by-hand/settings.json
python3 ~/git/multi-agent-dashboard/swimlanes.py install --hooks-only --agent codex --settings ~/swimlanes-by-hand/hooks.json --keep-codex-sandbox
```

```powershell
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" install --hooks-only --agent claude --settings "$env:USERPROFILE\swimlanes-by-hand\settings.json"
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" install --hooks-only --agent codex --settings "$env:USERPROFILE\swimlanes-by-hand\hooks.json" --keep-codex-sandbox
```

**2. Copy them.** Make a copy of the real file first. Then add the two entries from `settings.json` to `.claude/settings.json`,
and the two from `hooks.json` to `.codex/hooks.json`. Keep everything that is already there. If there is a `UserPromptSubmit`
or `Stop` list, add ours at its end.

If step 1 fails too, write them yourself. This is Claude Code's on macOS and Linux. `PYTHON` is the full path of Python, such
as `/usr/bin/python3`, and `CLONE` is the full path of the clone:

```json
{
  "hooks": {
    "UserPromptSubmit": [
      {"hooks": [{"type": "command", "command": "PYTHON", "args": ["-I", "-c", "import sys;sys.path.insert(0,sys.argv[1]);from importlib.util import find_spec;find_spec('swimlanes') and __import__('swimlanes').swimlane_hook(*sys.argv[2:])", "CLONE", "claude", "PYTHON"], "timeout": 10}]}
    ],
    "Stop": [
      {"hooks": [{"type": "command", "command": "PYTHON", "args": ["-I", "-c", "import sys;sys.path.insert(0,sys.argv[1]);from importlib.util import find_spec;find_spec('swimlanes') and __import__('swimlanes').swimlane_hook(*sys.argv[2:])", "CLONE", "claude", "PYTHON"], "timeout": 10}]}
    ]
  }
}
```

**3. Codex's sandbox,** only if the person said yes. In `.codex/config.toml`, add the full path of the data folder to
`writable_roots`:

```toml
[sandbox_workspace_write]
writable_roots = ["/home/sam/agent-swimlanes"]
```

If the file has `default_permissions`, Codex doesn't accept that. `install` and `doctor` print the line to use instead.

**4. The skill.** Copy `skills/track-swimlanes/SKILL.md` from the clone to `.claude/skills/track-swimlanes/SKILL.md`, and for
Codex to `.agents/skills/track-swimlanes/SKILL.md`. Replace every `{{swimlanes}}` with the command, using full paths, such as
`/usr/bin/python3 /home/sam/git/multi-agent-dashboard/swimlanes.py`. Use the same Python as in the hooks.

**5. The rule.** Add these lines to `.claude/CLAUDE.md` and `.codex/AGENTS.md`, with the text of `skills/global-rule.md` in the
middle and the same replacement. If `CLAUDE.md` imports `AGENTS.md`, add them only to `AGENTS.md`.

```
<!-- swimlanes:begin - swimlanes.py install replaces everything from here to swimlanes:end -->
<!-- swimlanes:end -->
```

**6. Check** with `doctor`, then go on with step 5 of the setup. If `doctor` only says that the skill or the rule is out of
date, your copy differs a little from what `install` would write, such as in Python's path. It still works.

## Look after it

### Update

Tell the person first. `install` updates the skill, the rule and the hooks if they changed.

```sh
git -C ~/git/multi-agent-dashboard pull --ff-only
python3 ~/git/multi-agent-dashboard/swimlanes.py upgrade-page
python3 ~/git/multi-agent-dashboard/swimlanes.py install
python3 ~/git/multi-agent-dashboard/swimlanes.py doctor
```

```powershell
git -C "$env:USERPROFILE\git\multi-agent-dashboard" pull --ff-only
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" upgrade-page
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" install
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" doctor
```

- `upgrade-page` puts the newest design around the same history.
- `git pull` prints what it updated, such as `1a2b3c4..5d6e7f8`. `git -C CLONE log --oneline 1a2b3c4..5d6e7f8` lists the changes, for
  telling the person. This guide may have changed too.
- If you [connected another agent](#connect-another-agent), `install` doesn't look after its files. Copy the text again, and the
  skill if you made a copy of it.
- If they said no to the sandbox change, it stays a no. `install` adds it only the first time, or with
  `--open-codex-sandbox`.
- If Codex's hooks changed, `doctor` says so, and the person approves them again.

### Back up

**Nothing backs up the history automatically.** This saves one file with everything in it, even while agents are working. A
second backup on the same day replaces the first:

```sh
mkdir -p ~/swimlanes-backups
python3 ~/git/multi-agent-dashboard/swimlanes.py export "$HOME/swimlanes-backups/swimlanes-$(date +%F).html"
```

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\swimlanes-backups" | Out-Null
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" export "$env:USERPROFILE\swimlanes-backups\swimlanes-$(Get-Date -Format yyyy-MM-dd).html"
```

- This is on the same disk, so a broken disk would take both. Ask the person where else to keep a copy, such as another disk or a
  synced folder. The file holds every prompt and reply, so it should be a private place.
- A backup program that copies the whole home folder, such as Time Machine, covers `agent-swimlanes` too.
- Don't put `agent-swimlanes` itself in a synced folder. Two machines would overwrite each other's work.
- **To restore,** close the agents, move the damaged `swimlanes.html` out of `agent-swimlanes`, and copy the backup there with
  the name `swimlanes.html`. Then run `doctor`.

### Move the clone

The hooks, the skill and the rule contain the clone's path, so install again from the new place:

```sh
mv ~/git/multi-agent-dashboard ~/multi-agent-dashboard
python3 ~/multi-agent-dashboard/swimlanes.py install
python3 ~/multi-agent-dashboard/swimlanes.py doctor
```

```powershell
Move-Item "$env:USERPROFILE\git\multi-agent-dashboard" "$env:USERPROFILE\multi-agent-dashboard"
py -3 "$env:USERPROFILE\multi-agent-dashboard\swimlanes.py" install
py -3 "$env:USERPROFILE\multi-agent-dashboard\swimlanes.py" doctor
```

Codex asks the person to approve the hooks again. Until `install` runs, nothing is recorded, but no agent is blocked.
Restart sessions that were open. Update the path in the files of [other agents](#connect-another-agent) too.

### Move the history to a new machine

1. On the old machine, [save a backup](#back-up) and copy that file to the new machine's home folder as `swimlanes.html`. The
   old machine keeps its own history, so stop using agents there first or the two will drift apart.
2. On the new machine, follow steps 1 to 4, but stop before `install`.
3. Check that the new history is still empty:

   ```sh
   python3 ~/git/multi-agent-dashboard/swimlanes.py list --all
   ```

   ```powershell
   py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" list --all
   ```

   If it isn't, stop. **Two histories can't be joined.** The old file still opens in a browser by itself.
4. Put the old history in place, give it the newest design, and carry on with `install`:

   ```sh
   cp ~/swimlanes.html ~/agent-swimlanes/swimlanes.html
   python3 ~/git/multi-agent-dashboard/swimlanes.py upgrade-page
   python3 ~/git/multi-agent-dashboard/swimlanes.py list --all
   ```

   ```powershell
   Copy-Item "$env:USERPROFILE\swimlanes.html" "$env:USERPROFILE\agent-swimlanes\swimlanes.html"
   py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" upgrade-page
   py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" list --all
   ```

Agent sessions don't move with it. A prompt on the new machine starts a new swimlane. Old folders are shown with their old
paths.

### Uninstall

**This keeps the history.** It removes the hooks, the skill, the rule and the sandbox folder, after making backups:

```sh
python3 ~/git/multi-agent-dashboard/swimlanes.py uninstall
```

```powershell
py -3 "$env:USERPROFILE\git\multi-agent-dashboard\swimlanes.py" uninstall
```

- **To check,** `list --all` still shows the history. `doctor` now reports the hooks, the skill and the rule as missing, which is
  what you want.
- **Other agents:** if you [connected one](#connect-another-agent), remove the text and any copy of the skill yourself.
- **The clone** is of no more use, but ask the person before you delete it. Uninstall first, because the command is in it.
- **What stays:** the `.backup-` files, including new ones from this uninstall. Files that `install` created, now empty. Codex's
  saved approvals of the two hooks, which do nothing by themselves.
- **Tell the person** that `agent-swimlanes/swimlanes.html` in their home folder still opens in any browser, what stays, and to
  restart sessions that are open. Delete `agent-swimlanes` only if they ask you to delete the history itself.
- **By hand:** in the hooks of `.claude/settings.json` and `.codex/hooks.json`, delete the entries that contain `swimlane_hook`.
  Delete the two `track-swimlanes` folders, the lines from `swimlanes:begin` to `swimlanes:end`, and `agent-swimlanes` from
  `writable_roots`.

## Windows Subsystem for Linux

**WSL counts as a separate Linux machine.** It has its own home folder, so it has its own clone, agent settings and history.
Agents that run in WSL record there, and agents that run in Windows record in Windows. The two histories aren't joined.

To record both, set up both: follow the Linux commands inside WSL, and the PowerShell ones in Windows. Don't point
`SWIMLANES_HOME` in one at the other's folder. The write lock doesn't work between them, so work could be lost.

If `open` finds no browser in WSL, open the file from Windows. It is at
`\\wsl.localhost\DISTRIBUTION\home\NAME\agent-swimlanes\swimlanes.html`. This hasn't been tried.

## Known limits

- **An interrupted turn looks unfinished.** If the person presses Esc, or the turn ends in an API error, the swimlane says that it
  is the agent's turn until the next prompt in that session.
- **Sessions that were open before `install`** may need a restart before they are recorded.
- **There is no automatic backup.** See [Back up](#back-up).
- **In manual permission mode, Claude Code asks before it runs the update command.** The prompts and replies are recorded
  either way. The person can add a rule to `permissions` in `.claude/settings.json` so that it doesn't ask. **Show them the rule, but
  don't add it for them.** Use the paths from the command that Claude Code asks about. On Windows, if it asks about the
  PowerShell tool, write `PowerShell` in place of `Bash`:

  ```json
  {"permissions": {"allow": ["Bash(/usr/bin/python3 /home/sam/git/multi-agent-dashboard/swimlanes.py update *)"]}}
  ```

- **In Codex's sandbox there is no network,** so PRs recorded there lack some details until someone runs `swimlanes.py refresh`.
- **Not recorded:** sub-agents, scripts such as `claude -p` and `codex exec`, and scheduled prompts.
- **Each machine has its own history.** Nothing syncs them.

## Common problems

Start with `doctor`. It changes nothing, and says what to do about most problems.

| What you see | What to do |
|---|---|
| `python3` or `py` isn't found, or is older than 3.9 | [Step 3](#3-get-git-and-python). On Windows, open a new terminal after installing |
| Windows says "Python was not found" and mentions the Microsoft Store | That `python` is only a link to the Store. Install Python as in step 3 |
| `install` says a settings file "isn't valid JSON" or "isn't in the expected form" | Nothing was changed. Show the person the line it names. Fix it with their yes, or [set it up by hand](#set-it-up-by-hand) |
| `install` says a skill "wasn't made by `install`" | A different `track-swimlanes` skill is there. Ask the person before moving it |
| `install` says a `swimlanes:begin` or `swimlanes:end` line has no partner | Someone edited the rule. Show the person, and remove that line with their yes |
| `doctor`: "Nothing is recorded until you approve the hooks" | [Step 5](#5-the-person-approves-the-codex-hooks), by the person |
| `doctor`: "Skipped Codex" or "Skipped Claude Code" | That agent has no folder here. Once it is used, run `install` again |
| `doctor`: "The clone is no longer at" or "Python is no longer at" | Run `install` again, from where the clone is now |
| `doctor`: "Optional: commands in Codex's sandbox can't write to" | The person's choice. If they want it after all, run `install --open-codex-sandbox` |
| `doctor` is fine, but a session isn't recorded | Restart that session. Check that `claude --version` is 2.1.139 or later |
| Prompts are recorded, but goals are only the first words of the prompt | The agent didn't run its update command. See [Known limits](#known-limits) about permission, or the sandbox line in `doctor` |
| "NOT SAVED: the swimlane file is locked by" | Another agent is writing. Wait a minute and try again. Don't delete the lock file |
| `open` finds no browser | Open the file that `swimlanes.py path` prints |
| The page doesn't show the latest work | Click the refresh button at the top right |
| Accents or other alphabets turn into `?` on Windows | Run `$OutputEncoding = [System.Text.UTF8Encoding]::new()` before piping text to the command |

If that doesn't help, `hook-problems.log` in `agent-swimlanes` lists what went wrong in the hooks. It never contains prompts.

## What has been tested

**With real apps.** "Not yet" means that nobody has tried it. It may work.

| App | macOS | Linux | Windows |
|---|---|---|---|
| Claude Code, terminal | Yes: 2.1.358, 2026-12-24 | Not yet | Not yet |
| Claude Code, desktop app | Yes: 2026-12-24 | Not yet | Not yet |
| Claude Code, VS Code | Not yet | Not yet | Not yet |
| Codex, terminal | Yes: 0.179, 2026-12-24 | Not yet | Not yet |
| Codex, desktop app (inside the ChatGPT app) | Yes: 2026-12-24 | Not yet | Not yet |
| Codex, VS Code | Not yet | Not yet | Not yet |
| The page in Chrome | Yes | Only automatically | Only automatically |
| The page in another browser | Not yet | Not yet | Not yet |

[The README](README.md#what-was-checked-in-each-app) lists what was checked in each app.

**Automatically, on macOS, Linux and Windows,** by GitHub Actions after every push:

- The commands in this guide, in an empty home folder: getting the clone, `init`, `install`, one turn, `doctor`, another agent's
  turn, setting up by hand, updating, backing up, moving, and uninstalling. The turn goes through the installed hooks, which
  are started the way Claude Code and Codex start them, with sample input. The apps themselves aren't run.
- The page, in Chrome.

**By an agent that hadn't worked on the project,** on 2026-12-24: it followed steps 1 to 6, updating, backing up, connecting Gemini and
uninstalling, in a throwaway home folder on macOS. Another agent played the person and the apps. The guide was corrected
as it went, and no agent has read the last corrections from the start.

**Not tested at all:** the commands in [step 3](#3-get-git-and-python), WSL, the rule under Known limits, and the
Gemini and OpenCode apps.
