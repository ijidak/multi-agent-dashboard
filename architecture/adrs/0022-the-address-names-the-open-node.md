# ADR 0022: The address names the open node

Date: 2026-12-25
Status: Accepted. Extends [ADR 0021](0021-links-to-a-swimlane.md)

## Context
A link could open a swimlane or node, but the address didn't change when the person opened another one. The owner wants
to bookmark the address and come back to the same node.

## Decision
- **The part of the address after `#` is the name of the node in the reading pane.** Closing the pane removes it.
- **The address is replaced, not added to.** Reading 20 nodes doesn't mean pressing Back 20 times to leave.
- **It changes a tenth of a second after the last move,** because browsers limit how often a page can change its
  address and holding an arrow key would reach the limit. A reload writes it first.
- A link to something that isn't there leaves the open node open, and the address goes back to naming it.

## Other choices considered
- **A step in the Back button for each node:** it makes leaving the page slow, and the list already shows where to go back to.
- **The folder, search and filters in the address too:** a name is enough to find a node in any folder. Those are kept
  through a reload ([ADR 0012](0012-keeping-an-open-page-current.md)).

## Consequences
- A bookmark still works after its swimlane is archived, or gets its real goal, as ADR 0021 describes.
- If a browser refuses to change the address, the rest of the page works as before.
