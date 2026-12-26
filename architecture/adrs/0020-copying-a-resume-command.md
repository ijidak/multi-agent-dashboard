# ADR 0020: Copying a command that resumes a session

Date: 2026-12-25
Status: Accepted

## Context
The owner wanted to get back into an agent session from any node in the list. The page can't start a program,
but the history already has what a command needs: the session's agent and ID, and each node's start directory.

## Decision
- **Copy Resume Command** copies `cd FOLDER && claude --resume ID` or `cd FOLDER && codex resume ID`. The data format
  doesn't change, so it works for swimlanes that were already recorded.
- It goes to the folder first, so the agent carries on where it was working. Claude Code 2.1.358 finds a session by its ID
  from any folder.
- The button is on every node, beside Copy Details, which stays at the far right. All of a swimlane's nodes give the same
  session: neither agent has a documented option to resume at an earlier turn.
- Sessions belong to the swimlane, not the node. The hooks give each swimlane one session ID. If one lists several,
  the newest that can be resumed is used.
- **Stored text can't become a command.** An ID may hold only letters, digits, `-` and `_`. A folder is quoted unless it is
  plain, and has to be a full path without control characters. Otherwise there is no button. Nothing runs until the person
  presses Enter, because no line break is copied.
- A Windows path gets PowerShell's rules: `;`, because Windows PowerShell has no `&&`, and doubled quotes.

## Other choices considered
- **A `resume` command in `swimlanes.py`:** it would need the clone's path in the page, for the same result.
- **Links that open the desktop apps:** they differ by app, and don't cover the terminal.
- **Gemini and OpenCode:** left out until someone has tried their commands.

## Consequences
- If an agent changes its resume option, change `RESUME` in `starter/swimlanes.html`.
- In Command Prompt, the Windows command doesn't work.
