## Swimlane history

The person keeps one history of all agent work, in swimlanes. Its command is `{{swimlanes}}`, and the
`track-swimlanes` skill explains it. If that file isn't on this machine, ignore this section.

- **Sub-agents:** if another agent started you, never write to it.
- **Claude Code and Codex:** hooks record every prompt and reply. A recorded prompt comes with a note that has an `update` command. Run it once, just before your final reply. List only work confirmed done.
- **A turn without that note**, when an earlier prompt had one (a background task, sub-agent or schedule started it): use `update` only to add finished work, commits and PRs. Never change the goal. If no prompt had the note, record nothing.
- **Agents without hooks**, such as Gemini and OpenCode: record your own turns with `prompt`, `update` and `handoff`, as the skill says.
- **"Mark this swimlane done: NAME":** run `{{swimlanes}} done NAME`, confirm it, and do nothing else.
- Never read or edit `swimlanes.html` yourself. If a command can't get the lock, tell the person. Otherwise don't mention the tracker in your reply.
