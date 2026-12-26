# ADR 0019: One button marks a swimlane done

Date: 2026-12-25
Status: Accepted. Changes ADRs 0007 and 0018, and departs from the specification's "Copy Done Prompt" button.

## Context
After [ADR 0018](0018-marking-done-on-the-page.md) each active swimlane had two buttons for the same thing: Mark Done,
and Copy Done Prompt, which copied a prompt to paste into an agent. The owner asked to remove the second.

## Decision
- The page has no Copy Done Prompt. Mark Done marks a swimlane done and archives it in one click.
- Agents and hooks still understand a prompt that starts with `Mark this swimlane done: NAME`, and
  `swimlanes.py done NAME` is unchanged.

## Consequences
- Safari, Firefox and exported copies have no button for this. People there ask their agent, or run the command.
