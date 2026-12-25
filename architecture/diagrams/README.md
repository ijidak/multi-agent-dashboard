# Swimlane architecture diagrams

Start with the [system map](#1-system-map) or jump to [registration](#2-registration),
[turn updates](#3-turn-updates), [archiving and reopening](#4-archiving-and-reopening),
[concurrent writes](#5-concurrent-writes) or the [example split](#6-a-new-goal-in-the-same-session).

Read the sequence diagrams from top to bottom. A solid arrow shows an action. A dashed arrow shows
information coming back, including data read from disk. The labels abbreviate commands. For a
complete example, see [the command guide](../../README.md#the-command).

## 1. System map

The live page holds every swimlane, including finished ones. The Python command reads the empty
template during setup and upgrades. The browser can open the live page by itself. Its theme and
reading position stay in the browser.

![System map showing the commands, private data folder, embedded JSON and browser scripts.](01-system-map.svg)

## 2. Registration

Each lane carries its own list of sessions. The first prompt registers the agent, surface and session
ID in that list. Steps **4A** and **4B** are alternatives. A new lane gets a unique name derived from
the root timestamp and goal. When the agent replaces the provisional goal, the command also updates
the names and references that depend on it.

![The prompt hook supplies the session ID. A missing or finished lane leads to a new root, while an active one gets a child.](02-registration.svg)

## 3. Turn updates

`update` fills in the latest prompt for that session at the event time. The agent can also give
`--reply-goal` for the person’s next step. The Stop hook supplies the final reply text, so the reply
can still be recorded if the agent omitted the update.

![The agent updates the prompt, saves an optional reply goal and hands the reply back to the person.](03-turn-updates.svg)

## 4. Archiving and reopening

In Chrome and Edge, **Mark Done** and **Reopen** on the page do the same without an agent, by leaving a change
for the next writer ([ADR 0018](../adrs/0018-marking-done-on-the-page.md)). The diagram shows the other way:

**Copy Done Prompt** puts instructions on the clipboard. After you paste them into an agent,
the prompt hook records a skip flag in the session notes so this administrative turn adds no nodes.
The agent runs `done NAME`. If you run the command directly, start at step 4. Run `reopen NAME` to
reverse the change. The dashboard keeps your current folder on reload. Open Archived to see
finished lanes or Active to see reopened ones.

![The done command records status and time. Archived displays the same lane on reload. Reopen clears the time and restores Active status.](04-archive-and-reopen.svg)

## 5. Concurrent writes

Even writers working on different lanes replace the same HTML file. This example follows a hook
that could not get the lock in time. The next writer processes pending changes in timestamp order
before its own. A change it cannot apply is kept with a `.failed` suffix.

![A blocked hook queues its event. The next writer replays events, swaps in a complete page, clears applied events and releases the lock.](05-concurrent-writes.svg)

## 6. A new goal in the same session

In this invented example, the 09:10 prompt starts a different project. Running
`python3 swimlanes.py new-lane --session demo-7` moves that prompt out of the first tree.
Both records list the same session. The newer root determines where its next prompt goes.

![Before the split the menu prompt belongs to the trail map tree. After the split it is the root of its own lane and the two earlier nodes stay together.](06-split-example.svg)

## Maintaining the diagrams

The SVGs are the editable originals. Open any one in a browser to zoom in, or edit the labeled
groups in a text editor. Keep the title, description and image text in sync. Check routing against
`Store.current_lane` and the `apply_*` functions in [the command](../../swimlanes.py), storage against
the [data format](../../docs/data-format.md), and the browser behavior against
[the dashboard template](../../starter/swimlanes.html). The [architecture guide](../Architecture.md)
links to the design decisions.
