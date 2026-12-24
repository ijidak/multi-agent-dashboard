# Building a Data Model And Visualization for Organizing Agent Work

## Problem

I tend to get lost as I work across many different agent tabs and threads, both in Claude Code and in Codex, both in the terminal and in the desktop apps.

I need a way of seeing a global history of everything you and I are working on across all our different sessions.

And that includes sessions I might have going with Claude Code cli, Codex cli, and Claude Code desktop, and Codex desktop.

## Idea

I'm thinking that what I need is a swimlane visualization where each swimlane tracks all of our actions within a thread including activities done by me and activities done by you.

Let's create a beautiful, aesthetically clean and uncluttered but colorful (where the colors are functional and have meaning) dashboard design that feels familar to anyone who has used web based email clients.

Notes: I need this to be portable as well, so that I can spin it up on any machine on which I do agent work. So, please provide enough information in the repo so that an agent on a different machine of mine can set this up, copy out the starting HTML file from the repo, and start working with the HTML file and create its own skills to share with agents on that machine. Generally I work on macOS, but I also do work on Linux and Windows. So, the instructions should allow any agent setting up this local workflow to set the workflow up on macOS, or Windows, or Linux.

## Design

Each swimlane would contain a tree where our initial goal is the root node, and each node in a tree has the following fields:

1. swimlaneName: Every swimlane should be given a unique name that incoporates the date and time we started (e.g. yyyy-mm-dd-hh-mm-ss) and the goal in kebab format (e.g. yyyy-mm-dd-hh-mm-ss-this-is-the-swimlane-goal). The node should have that swimlane name as a field.
1. name: A node name. The node name format should be the same as the swimlane format except that the node name is the sub-goal of the node in kebab format and the created date of the node.
1. goal: **The goal/sub-goal we're trying to accomplish at this node** and all of it's children. (e.g. it might end up being a leaf node, but generally if there are children the children are simply our next steps as we tried to accomplish an ancestor goal)
1. promptOrInstructions: The prompt or instructions at this node (I say prompt or instructions because if you -- the agent -- are the actor then it's called a prompt, and when I'm the actor it's called instructions. But it's basically a prompt as well, even for me. So, you can choose what the field name will be to make it understandable for both me and any agent using this tree format. So, when you give me follow-up tasks, all of the tasks at the end of the turn go into one node for me.)
1. timestamp: The timestamp indicating when this node was created (so when the task(s) at the end of a turn was given to me or when I gave the prompt to the agent.)
1. parent: The name of the parent node -- This allows us to render the full tree. The root node would have no parent node name.
1. actor: The name of the actor responsible for carrying out the work or making sure the work gets done. In the case of a prompt from the user, this would typically be the Agent's name (e.g. Claude, Codex, Pi, Gemini, OpenCode, etc.). In the case of the human, this would typically be the Human's name (e.g. Ayo, Bob, Sam, etc.). If the user's name is unknown, just use User as the name.
1. workCompleted: This is populated with a quick bulleted summary of what was completed after work is confirmed done.
1. startDirectory: The directory in which the agent session started (e.g. from which the agent was launched)
1. directoriesTouched: The directories in which we mutated state. (e.g. made any sort of change)
1. repositoriesTouched: The repositories in which we mutated state. (e.g. made any sort of change)
1. commits: The commits we created at this node. Commits should be a complex object that has the fields: 
    1. hash - the full sha hash
    1. repo - repo name in `{organization}/{repo}` format
    1. branch - the branch name the commit was added on
    1. pushedToOrigin - true|false
    1. pr - The PR it's a member of, if any
1. prs: The PRs we created at this node. PRs should be a complex object that has the fields:
    1. url - The full url to the PR
    1. repo - repo name in `{organization}/{repo}` format
    1. branch - the branch name the PR merges
    1. merged - true|false
    1. dateCreated - The date the PR was created

### Avoiding Noise

To avoid noise, nodes are only needed at the beginning and end of turns. For example, work dispatched to sub-agents does not need a node. (e.g. When a user sends a new prompt or when the agent finishes it's turn and hands control back over to the user.)

### Adding a New Swimlane

Every time I start a new agent thread or we cutover to a totally unrelated goal in an existing agent thread, please create a new swimlane.

### Swimlane Dashboard

There should be a dashboard that shows all active swimlanes stacked vertically with each swimlane taking up the entire horizontal screen width.

#### The Swimlane / Node List -- Effectively an Email Inbox

The list of swimlanes should look just like an email inbox where we show: Date & Time we started the work, the "Subject"-equivalent text is the "Goal text" from the root node, the "Sender"-equivalent text is the actor name (e.g. Codex, Claude, or the User -- using the user's name if you know the name. For example, you'll know that I am Ayo.).

A swimlane is really just a tree with a root node. So, the list of swimlanes is really just a list of root nodes.

#### Swimlane / Node List Operations

Sort: The user should be able to sort by Date ascending and descending.

Filter: The user should be able to filder by all of the structured fields on a node.

Search: 
- Search by Goal: The user should be able to search the node list which searches goal text with a syntax like: `goal:some goal text`
- Search by All text: If the user just types in text with no `field:` prefix, then the search should do a full-text search across all node data except date.

#### Additional Condensed View UI Elements

On the far right (but always on-screen -- in other words right-aligned to the edge of the screen), should be a "Copy Details" button that copies out all of the information in a node formatted as markdown. Each field name should be a heading / subheading and the field contents are the body text.

Prompts should be quoted in code blocks:

```
{the original prompt or response text with instructions for the user}
```

#### Expanding Nodes

Every node (thus, including the root itself) should be expandable with something like a `>` symbol. 

Expanding should push all nodes down to make space for child nodes.

Child nodes should be shown slightly indented. Maybe only 5 pixels to avoid losing a lot of horizontal space, especially because as we expand children of children the indent continues to increase at every level.

Child nodes should started in condensed view themselves and should be expandable as well.

#### Details Pane

Like the reading pane in an email application, clicking on a node in the nodes list should open a "Reading Pane" below the list of nodes.

Viewing the details pane reduces the space for the node list. But the user can use scrollbars to scroll up and down the swimlane / node list, just as they would in email.

The details pane should show all of the data in the fields on a node as HTML.

The details pane should have a close button (likely an `x`) so that the details pain can be dismissed to free up more screen real estate.

### Marking a Swimlane Done

Each swimlane should have a "Copy Done Prompt" button that when I click, it copies a prompt to my clipboard that I can paste into my agent (Claude or Codex) that then updates the on-disk data to mark the root node done. Marking the root node done should move it to an "Archived" tab in the visualization that shows old swimlanes collapsed to just the Condensed view.

## Active vs Archived View

Just like for an email web app, we should have a left pane that shows different folders.

For now, the only supported folders are "Active" and Archived".

The view is identical for both Active and Archived. The only difference is that "Active" shows swimlanes that are not completed. And "Archived" shows swimlanes that have been marked completed.

## Web App Architecture, Location, and Data Storage

### Web App Arhictecture

The web app should be fully contained in a single HTML file with the data inside of the HTML file. That way I can copy the file and move it anywhere and everything renders and all of the data is there with it. This makes the entire web app highly portable.

Note: I am concerned about how having the data in a single file can elevate token usage. If there is a way you can design is such that the entire HTML file doesn't have to be read every time an agent wants to edit node data, that would be excellent.

### Data Storage
Data should be stored in whatever format is easily durable. My thought is that it should just be JSON or JSON lines where each swimlane is a single JSON line.

### Shared Data Write

All agents running on my machine will need to be able to edit this file simultaneously. Use a separate file to represent a write lock.

It's up to you whether you feel this should just be a text file or a SQLite file or something else.

When an agent wants to edit the data in the HTML file, it should first check if another agent is holding the write lock. If so, it should wait a bit (maybe ten seconds) and try again. If after three attempts the write lock can not be obtained, the agent should report back to the user.

### Shared Agent Skill(s)

Every agent on my machine will need to know about this swimlane tracker so that they can write to it whenever we do work. Please modify Hal accordingly and create skills that any agent on this machine can use to manage the data in this swimlane tracker.