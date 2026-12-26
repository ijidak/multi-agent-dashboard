# ADR 0007: The dashboard's layout and what each color means

Date: 2026-12-24
Status: Accepted

[ADR 0017](0017-dashboard-themes.md) updates the layout, interface colors and choice of theme.
[ADR 0019](0019-one-button-marks-a-swimlane-done.md) removes Copy Done Prompt.

## Context
The dashboard has to feel familiar to anyone who has used web email, stay uncluttered with hundreds of
swimlanes, and be colorful with every color meaning something. It is one file with no outside parts.

## Decision

### Layout
- **Left pane:** the folders Active and Archived with their counts, then a key to the colors.
- **List:** one line for each swimlane, newest first. From left to right: expand, actor and number of
  nodes, goal, whose turn it is, when it started, Copy Done Prompt, Copy Details.
- **Reading pane:** below the list, resizable, showing every field. What people read (completed work,
  the prompt, commits, PRs) is on the left. Short facts are on the right, where an empty field says "None".
- A child steps in by 5 pixels. In a window too narrow for the list to be one line, a row becomes two
  or three lines, and indentation stops growing at 30% of the width so the goal stays readable.
- In a narrow window the copy buttons become icons with the same names for screen readers and tooltips.

### Colors

| Color | Meaning | Also shown as |
|---|---|---|
| Blue | The person | A figure, and their name |
| Orange | Claude | A star, and the name |
| Green | Codex | A terminal prompt, and the name |
| Purple | Any other agent | A diamond, and the name |
| Yellow | Waiting on you | The words, and a bold row like unread mail |
| Pink | Found by your search or filters ([ADR 0010](0010-search-and-filters.md)) | Darker text than the rows around it, and "Match" for screen readers |

Nothing else is colored. Folders, selection, links, focus, "Done", "Merged" and "Not pushed yet" are
neutral and use words. A new color needs a meaning, a line in the key and a row in this table.

Colors are CSS variables with one set for light and one for dark, chosen by the system setting. Text
has a contrast of at least 4.5 to 1 in both, which a test checks.

### Whose turn it is
The last node in `nodes` decides. If its actor is the person and the swimlane isn't done, it is waiting
on them. The mark is on the swimlane's row and on that newest node.

### Safety
- Stored text only ever becomes text nodes. The page has no code that turns a string into HTML.
- Prompts are formatted by a small reader that returns plain objects, which become elements from a
  fixed set. Only `http` and `https` links work. "Show as plain text" shows the prompt as stored.
- A content security policy in the page makes the browser refuse anything from outside the file.

### Speed
Only expanded nodes have rows, expanding changes only the rows beneath, and the browser skips drawing
rows that are off screen.

## Alternatives not taken
- **A color for each swimlane, repository or status:** more color, but none of it would mean anything
  at a glance.
- **Guide lines for every level:** 40 lines side by side looked like a barcode. One edge per row shows
  the same steps.
- **A Markdown library:** it would have to be copied into the page, and most return HTML text.
- **A switch for dark mode:** the system setting is enough for now.

## Consequences
- The script is in two parts. `swimlane-model` needs no page, so Node can test it. `swimlane-app` draws.
- Sorting, filters and search belong in `shownLanes()`.
- Formatting covers common Markdown, not all of it. Anything it doesn't know stays as typed.
- The done prompt can't name the clone's folder, because the data doesn't record where it is.
