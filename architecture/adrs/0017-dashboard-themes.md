# ADR 0017 — Dashboard appearance

Date: 2026-12-24

Status: Accepted

## Context

The original page followed the operating system. Someone who uses a dark desktop wants a brighter
inbox and a way to switch back. The dashboard still needs to work offline in one file, including
when a browser restricts storage for local files.

## Decision

Open in Light by default. The header offers Light, Dark and System. Only System follows changes to
the device's color scheme. The three buttons expose the selection with `aria-pressed` and keep their
accessible names when space allows only icons.

The script in the head reads a single preference from `localStorage` under
`swimlanes:theme:<pathname>`. It sets `data-theme` on the root before the browser paints the page.
Each palette sets the CSS `color-scheme` too, so native controls match. Switching changes the palette
in place and leaves the tree, search, scroll positions and reading pane alone.

The search box, refresh time and appearance controls share the top bar. A second bar holds the open
folder's counts, filters and sort. Wide lists have column headings. Rows use icons for both copy
actions at every width to leave space for the goal. Each has a tooltip and an accessible name. The
reading pane shows the full labels.

Indigo indicates interactive controls, focus and selection. Actor icons and status labels keep the
meanings from [ADR 0007](0007-dashboard-layout-and-colors.md). A clock and a bold goal distinguish
waiting items. Search matches stay pink. Both palettes use a minimum text contrast of 4.5 to 1.

## Consequences

- The choice persists across reloads and browser restarts where the browser permits storage.
  If storage fails, switching still works until the next load.
- The tab's reading position remains in session storage as described in
  [ADR 0012](0012-keeping-an-open-page-current.md). The appearance preference can outlive the tab.
- Saving the choice in the embedded settings would require writing to the history file and would
  carry the preference into exports. Keeping it in the browser lets each copy have its own appearance
  and leaves the data format unchanged.
