# ADR 0012: How an open page stays current, and how it gets a new design

Date: 2026-12-24
Status: Accepted

## Context
The page and its data are one file ([ADR 0001](0001-one-html-file-is-the-data-store.md)). A page opened from
disk can't read its own file again, so seeing new data means reloading the whole page. The design in the
clone also changes over time, while the live file holds data that must not.

## Decision

### Reloading
- The page reloads when the person comes back to its tab or window and it was loaded over 30 seconds ago.
  It never reloads while they stay on it.
- It waits until nothing has been pressed, typed or scrolled for 0.3 seconds, so a click that brings the
  window forward still counts.
- It doesn't reload while text is selected, or while they are using a text field or filter. It catches
  up when that ends. Words left in the search box from earlier don't hold it up.
- The Refresh button always reloads. The time beside it says when the data was loaded.

### Keeping the person's place
- The page saves its place as it goes away, so the browser's own reload keeps it too. It saves the folder,
  sort, search, filters, expanded nodes, open node, pane size and both scroll positions.
- It is saved in `sessionStorage`, under a key with the file's path because files opened from disk can share
  one store. If that is refused or full, it goes in the tab's `history.state`.
- A node is remembered by its swimlane, name and time. It is looked for by both names, then by its name
  alone because it can move, then by its time because its name changes once. A time that two nodes share is
  not used, so the page never opens the wrong node.
- The list is lined up with a row that was on show, not with a distance in pixels, so new swimlanes above
  don't push it down. At the very top it stays at the top, where new swimlanes appear.
- The node being read stays open even if its swimlane was archived and has left the list.
- A saved place that can't be used is ignored.

### New designs
- `upgrade-page` fills the newest `starter/swimlanes.html` with the lines from the live file, through the
  same lock and swap as any other write.
- The previous page is kept as `swimlanes.backup.html`. There is one backup. Running the command again with
  no newer design leaves it alone.

### Opening
`open` asks macOS and Windows which app opens web links, because a `.html` file can belong to an editor. On
Linux, Python's `webbrowser` does the same through `xdg-settings`. `BROWSER` overrides all three.

## Alternatives not taken
- **A small web server that sends changes:** another program to keep running on every machine.
- **Reloading on a timer:** it interrupts reading, and nobody is looking most of the time.
- **Marking exported copies so they don't reload:** a copy could no longer be put back as the live file.

## Consequences
- A reload with 500 swimlanes of 40 nodes takes about 0.3 seconds, or 1 second with every node expanded.
- A copy that was moved or deleted while open shows the browser's "file not found" page when it reloads.
- "Loaded" in an exported copy means when that file was read, not when it was exported.
