# ADR 0009: How search and filters match

Date: 2026-12-24
Status: Accepted

## Context
The specification asks for `goal:` search, search of all node data except dates, and a filter for every
structured field. It leaves open how words match, and it has to stay smooth with 20,000 nodes.

## Decision

### Search
- Every word has to be in the same node, in any order. Quotes keep a phrase together. Part of a word
  matches. Capital letters and accents are ignored.
- `goal:` counts only at the start of the search.
- Names begin with a date and time, so search skips that part of `name`, `parent` and `swimlaneName`.
  Otherwise `2026` would find everything. A date someone wrote in a prompt is ordinary text.
- `parent` and `swimlaneName` repeat the name of another node. They count towards a match, but at least one
  word has to be in the node's own data. Otherwise a word in the first goal would mark every node in the
  swimlane. The same swimlanes are found either way, because the node they name matches.
- True and false values have no words to search. They have filters.

### Filters
- All filters and the search have to match one node. Commit filters have to agree on one commit, and PR
  filters on one PR.
- Repository covers touched repositories and those of commits and PRs. Branch covers commits and PRs.
- Pickers offer one value at a time, taken from both folders so they don't change with the folder.
- Dates use the clock of the person looking, and include all of the first and last day.
- "Not yet" means recorded as false. Unknown matches neither choice.

### On the page
- While searching, only the ways to matches are open. What was open before returns afterwards. The node
  being read stays open while its swimlane is still listed.
- Matches are pink, a new color with that one meaning. Searched words are also marked in the reading pane.
- The list draws 60 rows while you type, 500 after a pause, and more as you scroll. One letter can match
  thousands of nodes, and drawing them all takes about half a second.
- Search waits for a 120 ms pause in typing. The text it needs is prepared in short steps once the search
  box has the focus.

## Alternatives not taken
- **Matching the whole search as one phrase:** `checkout slow` would find nothing.
- **Fuzzy matching:** it is harder to see why something was found.
- **An index stored in the file:** it would grow the file and every writer would have to keep it right.

## Consequences
- The browser's own find command sees only the rows drawn so far.
- Pressing End after a search with thousands of matches pauses for about half a second.
