# ADR 0014: Recording Codex

Date: 2026-12-24
Status: Accepted. Applies [ADR 0004](0004-hooks-record-turns.md) and [ADR 0011](0011-how-the-hooks-work.md) to Codex

## Context
Codex has the same two hooks as Claude Code. The answers below come from real terminal sessions with Codex
0.179 and its 0.180 background server on macOS, with a temporary `CODEX_HOME`, and from Codex's published source.

## What Codex does

| Question | Answer |
|---|---|
| Does the added context reach the model? | Yes |
| Does `Stop` run for sub-agents? | No. They send `SubagentStop`, which we don't install |
| And for `/review`? | No, but the review's own prompt does run `UserPromptSubmit`, with the main session's id |
| A prompt sent during a turn? | Its hook runs when Codex reads it, so prompts and replies are already in order |
| Is the session file there at the first prompt? | Yes. `codex exec --ephemeral` sends `null` as its path |
| Can `update` write to the data folder? | No, the sandbox blocks it: "Operation not permitted" |

## Decisions

**Who is typing comes from the session file's first line.** A session is skipped if its `source` is an object
(a sub-agent or review), `exec` or `mcp`, or if its `thread_source` isn't one a person types in. An unknown
`thread_source` is also logged, so `doctor` shows it. If the line can't be read, the turn is recorded without an
app, because losing a turn is worse than an extra one. A path of `null` is different: Codex is saying that it
keeps no record of this session, so neither do we.

**The app comes from `originator`.** In the terminal `source` says `vscode`, so it can't tell the apps apart.

**One command line that suits every shell.** Codex takes a string, not a list, and gives it to the person's shell. On
Windows that is PowerShell or cmd. The line starts with a name that needs no quotes, because PowerShell doesn't run a
quoted one, and quotes only the words that need it, because the `py` launcher doesn't understand `"-3"`.

**The data folder is added to `writable_roots`.** Nothing else in `config.toml` changes. Python's standard library
can't write TOML, and 3.9 can't read it, so a few careful patterns find the right line. Anything unexpected is left alone
and reported. Codex doesn't allow `writable_roots` together with `default_permissions`, so there the person adds
one line.

**The person can say no to that.** It loosens a safety setting, so `install --keep-codex-sandbox` leaves `config.toml` alone.
Every turn is still recorded, because hooks run outside the sandbox. What is lost is that Codex has to ask before it can run
`update`, so goals and completed work may be missing. No choice is stored. `install` adds the folder only when it first adds
Codex's hooks, so installing again after an update can't undo a no. `--open-codex-sandbox` adds it later. `doctor` can't
tell a no from a line that was lost, so it never calls this a problem: it says that it is optional, what is lost and how to
change it.

**`doctor` checks the approval, and nothing grants it.** Codex saves a hash of each approved hook in `config.toml`.
`doctor` works out the same hash to tell approved, changed and unapproved hooks apart. That hash isn't documented. If
Codex changes it, `doctor` will wrongly ask for a look at `/hooks`, and recording carries on.

**Both agents are checked before either is changed.** A damaged file for one leaves both as they were.

## Consequences
Codex ties an approval to a hook's position in the file. Ours go last, so installing doesn't disturb others. Removing
them, or installing again from a moved clone, can make Codex ask again about hooks that were added after ours.

The sandbox has no network, so PRs recorded there lack details until someone runs `refresh`. A commit that was
already pushed doesn't get the link to its PR, because `refresh` skips those.

A review that the person starts with `/review` isn't recorded, because it has no `Stop` event to complete it.

The desktop app, VS Code and Codex on Linux and Windows haven't been tried with a real session.
