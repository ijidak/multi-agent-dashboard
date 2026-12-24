# ADR 0013: Later replies are added, not swapped in

Date: 2026-12-24
Status: Accepted

## Context
An agent can finish more than once without a new prompt: another hook asks it to continue, or background
work reports back. Rule 2 of the data format first said that the newer reply replaces the older one. A
short last remark could then erase a full report from the history.

## Decision
A later reply goes into the same node, below the earlier text, with a line of `---` between them. The
format is unchanged, so `schemaVersion` stays 1.

## Alternatives not taken
- **Replacing the text:** loses the reply the person needs to act on.
- **A new node for each reply:** adds noise. The specification wants nodes only where control changes hands.

## Consequences
A long unattended session can build up a long node. Nothing the person was told is lost.
