# ADR 0018: Marking a swimlane done on the page

Date: 2026-12-24
Status: Accepted. [ADR 0019](0019-one-button-marks-a-swimlane-done.md) removes Copy Done Prompt.

## Context
Marking a swimlane done meant copying a prompt into an agent. The owner wanted buttons on the page, without a
server. A page opened from disk can't run a command, and an agent may be writing `swimlanes.html` at any moment.

## Decision
- **Mark Done** and **Reopen** write one small file to `pending/`, the same as a hook that couldn't get the lock.
  The next writer applies it with the existing `done` and `reopen` changes. The page never writes `swimlanes.html`.
- The page uses the browser's File System Access interface. The person chooses the data folder once, and the
  handle is kept in IndexedDB. The page looks in the chosen folder's `swimlanes.html` for the swimlane first, which
  refuses a wrong folder and finds the swimlane's present name if it has changed.
- The change shows at once. Until a writer has applied it, a reload would show the old state, so the page
  keeps the change in `localStorage` under `swimlanes:waiting:<pathname>`. It drops it when the data agrees, or when
  the file was saved over 10 seconds after the change. By then the change was applied or set aside as `.failed`.
- The page doesn't reload itself while the browser's folder or permission window is open.
- The buttons appear only on a page opened from disk as `swimlanes.html`, in a browser with the interface.
  Copy Done Prompt stays for every other case.

## Alternatives not taken
- **A local server:** another program to keep running on every machine.
- **A custom link such as `swimlanes://done/NAME`:** it needs a handler installed differently on each system, and
  the browser asks before opening it too.
- **Writing `swimlanes.html` from the page:** the page can't take the operating system's lock, so it could
  overwrite an agent's work.

## Consequences
- Chrome and Edge only. Safari and Firefox don't offer the interface.
- The browser may ask again after a reload, unless the person chooses "Allow on every visit".
- Chrome treats all pages opened from disk as one site. After "Allow on every visit", another HTML file opened
  from disk in the same browser could reach the data folder too.
- `swimlanes.html` itself changes only when something next writes. Every command that reads includes what is waiting.

## How it was checked
The automatic tests stand in for the browser's folder window, which headless Chrome can't show. On macOS, Chrome
for Testing 136 was also used with a real folder and Chrome's real permission prompts: marking, reloading,
reopening from the remembered folder, and a later write applying the changes. The folder was handed to the page by
drag and drop, so the folder window itself wasn't covered. Edge, Linux and Windows weren't tried by hand.
