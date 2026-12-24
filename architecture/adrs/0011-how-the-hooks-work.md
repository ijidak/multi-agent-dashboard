# ADR 0011: How the hooks work

Date: 2026-12-24
Status: Accepted. Adds the details to [ADR 0004](0004-hooks-record-turns.md)

## Context
ADR 0004 decided that hooks record every turn. Building them for Claude Code raised questions that its
documentation only partly answers. The answers below come from real terminal sessions with Claude Code
2.1.358 on macOS.

## Decisions

**A missing clone does nothing.** Python exits with code 2 when a script isn't there, and Claude Code takes
2 to mean "refuse this prompt". Deleting the clone would have blocked every prompt. The hook therefore
starts Python with a one-line program that looks for `swimlanes.py` and quietly stops if it is gone.

**No shell.** The settings entry uses `args`, so paths with spaces need no quoting on any system. This needs
Claude Code 2.1.139 or later.

**`Stop` waits for the write.** It could run in the background, but then the next prompt could be recorded
before the reply to the last one. It takes about 0.15 seconds, after the reply is on the screen.

**What is skipped.** Events with an `agent_id` are from sub-agents. A prompt that starts with a known marker,
such as `<task-notification`, was written by Claude Code. An unknown `CLAUDE_CODE_ENTRYPOINT` is skipped
and logged, so `doctor` shows it. A script started inside a terminal session still says `sdk-cli`.

**What is removed from a prompt.** Claude Code puts `<pasted_content>` lines around pasted text, and an editor
puts the open file in front. Without removing them, a pasted "Mark this swimlane done:" prompt would not
be recognized.

**Two facts come from the transcript.** Its format isn't documented, so if it changes, the hook records the
turn as if these cases didn't exist.

- A scheduled task or `/loop` sends plain text that looks typed. The transcript says it was scheduled.
- A prompt sent while Claude works reaches the hook at once. Claude either reads it during that turn or
  answers it in the next one. In the second case the first reply is recorded just before the waiting
  prompt, one millisecond earlier. Otherwise the next reply would replace it.

**Turns that continue.** A background task's notice or another `Stop` hook can make Claude finish again
without a new prompt. The newer reply is added below the older one, as rule 2 in the data format says ([ADR 0013](0013-later-replies-are-added.md)).

## Consequences
A turn that the person interrupts, or that ends in an API error, has no `Stop` event. Its swimlane looks
as if Claude is still working until the next prompt.

If the agent runs `update` after the person sends another prompt, the details go to that newer prompt.

In Claude Code's manual permission mode, the agent's `update` command asks for permission like any other.
`install` doesn't add a rule to allow it, because that is the person's choice.
