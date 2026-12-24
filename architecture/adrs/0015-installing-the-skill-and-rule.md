# ADR 0015: Installing the skill and the rule

Date: 2026-12-24
Status: Accepted

## Context
Every agent on a machine has to know that the tracker exists. An agent loads a skill only when it seems
relevant, so a short rule in its global instructions has to point there. Those instructions belong to the
person. They can be links into another repository, and Claude Code's file often imports Codex's.

## Decisions

**Where they go.** Checked against each product's documentation on 2026-12-24:

| | Skill | Rule |
|---|---|---|
| Claude Code | `~/.claude/skills/`, or `skills/` in `CLAUDE_CONFIG_DIR` | `CLAUDE.md` in the same folder |
| Codex | `~/.agents/skills/` | `~/.codex/AGENTS.md`, or the same file in `CODEX_HOME` |

Codex reads `AGENTS.override.md` instead when that file exists and isn't empty, so the rule goes there then.
Gemini and OpenCode read `~/.agents/skills` too. `install` doesn't change their instructions.

**Copies with real paths, not links to the clone.** The skill has to contain the exact command for this
machine. The clone holds templates with `{{swimlanes}}` where the command goes, because the repo is public.
After a `git pull`, `doctor` says that the copies are out of date and `install` renews them.

**Each agent loads the rule once.** `install` works out which files each agent loads, following links and
Claude Code's `@` imports up to four files deep. Codex doesn't expand imports, so its own file always gets
the rule. Claude Code's file gets it only if nothing it imports has it. If an import is added later, the
next `install` removes the second copy. An import of a file that `install` is about to create counts too.

**Only the block changes.** It sits between two HTML comments, which Claude Code removes before loading. The
rest of the file stays the same to the byte, including its line endings, and `uninstall` restores it exactly.
A begin or end line without its partner stops everything, because guessing could delete the person's text.

**The rule names no particular machine.** People share their global instructions between machines, so the
rule writes the clone's path with `~` where it can, and says to ignore it where that file doesn't exist. The
skill keeps full paths, because every machine gets its own copy.

**Backups go beside the link, not the real file.** The real file may be in a repository, where a copy could
be committed by accident. This now applies to the settings file too.

**Check first, then write.** Anything in the way is found before the first change: a skill of the same name
that `install` didn't make, a skill folder linked to the clone's template, or a file that isn't UTF-8.

**Agents that aren't used are skipped.** Without `~/.codex`, nothing is added for Codex unless `--agent codex`
asks for it. `--hooks-only` leaves out the skill and the rule, in `install`, `uninstall` and `doctor`.

**How an agent knows a hook recorded the turn.** The hook's note is the sign. A later turn without one was
started by a background task, a sub-agent or a schedule. There, `update` lands on the person's last prompt,
so the agent may add finished work but must not change the goal. If no prompt in the session had a note, the
session isn't tracked, such as a script, and Claude Code and Codex record nothing.

## Consequences
Removing Claude Code alone can't take the rule away while it imports the file Codex uses. `uninstall` says so.

An import written in a way that Claude Code reads and this doesn't would give it the rule twice. That costs
about 250 tokens and does no other harm.
