# Data format

The contract shared by the command, the hooks and the dashboard. Change it only with an ADR and a
new `schemaVersion`.

## Where it lives

| File | Purpose |
|---|---|
| `~/agent-swimlanes/swimlanes.html` | The dashboard and all of its data, in one file |
| `~/agent-swimlanes/swimlanes.lock` | The write lock |
| `~/agent-swimlanes/pending/` | Changes a hook couldn't write in time, and changes made on the page, applied by the next writer |
| `~/agent-swimlanes/links/SESSION.html` | Opens the dashboard at that session's current swimlane, whose name is its `<title>`. Not part of the history ([ADR 0021](../architecture/adrs/0021-links-to-a-swimlane.md)) |
| `~/agent-swimlanes/session-notes.json` | Facts that last one turn. Not part of the history ([ADR 0008](../architecture/adrs/0008-session-notes.md)) |

`~` is the user's home folder on every operating system (`%USERPROFILE%` on Windows). The
`SWIMLANES_HOME` environment variable chooses a different folder. Each machine has its own file.

## Inside the page

Two data tags sit in the HTML:

```html
<script type="application/json" id="swimlane-settings">
{"schemaVersion":1,"userName":"Ayo"}
</script>
<script type="application/x-ndjson" id="swimlane-data">
{"schemaVersion":1,"swimlaneName":"...","status":"active","doneAt":null,"sessions":[],"nodes":[]}
</script>
```

- `swimlane-data` holds **one swimlane per line**.
- Every `<` inside either tag is written as `\u003c`, so stored text can never close the tag.
- `userName` is the human's name, or `User` if unknown. A node whose `actor` equals it belongs to the human.

## Swimlane

| Field | Type | Meaning |
|---|---|---|
| `schemaVersion` | number | `1` |
| `swimlaneName` | string | Unique name, built from the root node's start time and goal |
| `status` | string | `active` or `done` |
| `doneAt` | string or null | When it was marked done |
| `sessions` | list | Objects with `agent` (`Claude`), `surface` (`Claude Code CLI`, `Codex Desktop`) and `id` |
| `nodes` | list | Every node, oldest first. The tree comes from each node's `parent` |

## Node

| Field | Type | Meaning |
|---|---|---|
| `swimlaneName` | string | The swimlane it belongs to |
| `name` | string | Unique name, built from the node's creation time and goal |
| `goal` | string | What this node and its children are trying to accomplish |
| `promptOrInstructions` | string | The prompt to the agent, or the agent's final reply to the human |
| `timestamp` | string | ISO 8601 with the time zone offset |
| `parent` | string or null | The parent node's `name`. Null for the root |
| `actor` | string | Who does the work next: `Claude`, `Codex`, or the human's name |
| `workCompleted` | list of strings | Short bullets, added once work is confirmed done |
| `startDirectory` | string or null | Where the agent session started |
| `directoriesTouched` | list of strings | Directories in which something changed |
| `repositoriesTouched` | list of strings | Repositories in which something changed |
| `commits` | list | Objects: `hash`, `repo`, `branch`, `pushedToOrigin`, `pr` (URL or null) |
| `prs` | list | Objects: `url`, `repo`, `branch`, `merged`, `dateCreated` |

`repo` is `{organization}/{repo}`. A repo without a remote uses its folder name. Unknown values are
null or an empty list.

## Names

`yyyy-mm-dd-hh-mm-ss-the-goal-in-kebab-case`, in local time. If a name is taken, add `-2`, `-3` and
so on. The goal part uses only `a-z`, `0-9` and `-`.

A new node starts with a provisional goal: the first 12 words of its text, up to any line of `---`. When the agent first sets
the real goal, the name is rebuilt and every reference to it is updated. After that it never changes.

## Rules

1. A prompt from the human creates a node whose actor is the agent.
2. The agent's final reply creates a node whose actor is the human. If the newest node is already a
   reply, the new text is added below it after a line of `---`, because an agent can finish several times
   without a new prompt.
3. Sub-agent work creates no nodes.
4. A new node's parent is the newest node in the swimlane, unless the agent names an earlier one.
5. A session's current swimlane is the newest one that lists that session. If it is done, the next
   prompt starts a new swimlane.
6. The prompt that marks a swimlane done begins with this exact line, so hooks can skip it and its
   reply: `Mark this swimlane done: <swimlaneName>`
