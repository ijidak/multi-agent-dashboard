# ADR 0021: Links to a swimlane

Date: 2026-12-25
Status: Accepted

## Context
The owner wanted the swimlane's name in the agent's status line, as a link that opens the dashboard there. A status
line is drawn many times a minute, so it has to find the name fast. The page is opened from disk, so there is no
server to read a path like `/swimlanes/NAME`.

## Decision
- **The part of the address after `#` names a swimlane or node.** The page switches to its folder, clears any search
  and filters, expands it and opens it in the reading pane.
- A name changes once, but always begins with the time. An old name still works if only one node has that time.
- **A link is followed once.** A reload keeps where the person went next. A new `#` in the same tab is followed.
- **Each session has a small page, `links/SESSION.html`,** that goes on to the dashboard. The next save after a session's
  change writes it, only if it differs. The newest 200 are kept.
- Its title is the swimlane's name, so a status line can read one small file instead of parsing the history.
- A session ID that isn't only letters, digits, `-` and `_` gets no link, because it becomes a file name.
- A link that can't be written is skipped. The history is already saved by then.

## Other choices considered
- **Linking straight to `swimlanes.html#NAME`:** the page supports it, but systems and terminals can drop the `#` part when they
  open a file, or read it as a line number.
- **A command that prints the current swimlane:** starting Python and reading the history takes over 0.1 seconds, and more
  as the history grows.
- **A local web server:** another program to keep running ([ADR 0012](0012-keeping-an-open-page-current.md)).

## Consequences
- Each click opens a new tab, because a link can't find a tab that is already open.
- `links/` is private data, like the rest of the folder.
