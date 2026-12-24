# ADR 0008: A small file for facts that last one turn

Date: 2026-12-24
Status: Accepted

## Context
Two facts about a turn have to be remembered between commands, and the data format has no field for
either of them:

- `update` accepts the goal for a reply node that doesn't exist until the agent finishes.
- A prompt that only marks a swimlane done isn't recorded. The reply to it must be skipped too, and
  it arrives later, from another process.

## Decision
`swimlanes.py` keeps them in `~/agent-swimlanes/session-notes.json`, keyed by session id. The file is
read and written under the same write lock as the page. A session's note is dropped when it is used
or when the next prompt arrives, and only the newest 200 are kept.

## Alternatives not taken
- **Creating the reply node early, with no text:** the dashboard would say a swimlane is waiting on
  the person while the agent is still working.
- **New fields in the swimlane data:** every reader of the format would have to know about them.

## Consequences
The file isn't part of the history. Deleting it loses at most the goal of a reply that hasn't been
recorded yet, and copying `swimlanes.html` still copies everything that matters.
