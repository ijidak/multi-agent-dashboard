# ADR 0004: Hooks record turns; agents add the meaning

Date: 2026-12-24
Status: Accepted

## Context
Instructions alone aren't reliable: an agent sometimes forgets. Claude Code and Codex both offer
`UserPromptSubmit` and `Stop` hooks, which receive the prompt and the final reply.

## Decision
Hooks create the nodes. The agent runs one `update` command per turn to add the goal, the completed
work, and commits and PRs. An agent without hooks records its own turns with the same command.

## Consequences
Every turn appears even when the agent forgets. Hooks must be fast and must never break a session,
so they always exit successfully. Codex asks the user to trust a new hook, which stays a manual step.
Sub-agents and scripted runs with no person present are skipped.
