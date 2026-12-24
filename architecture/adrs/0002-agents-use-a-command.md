# ADR 0002: Agents use a command and never open the file

Date: 2026-12-24
Status: Accepted

## Context
Reading the whole HTML file on every edit would use more and more tokens as history grows.

## Decision
All reads and writes go through `swimlanes.py`. Agents are told never to read or edit the page.

## Consequences
The token cost of a turn stays constant. Locking, escaping, naming and redaction are done in one
place. An agent must be able to run Python.
