# ADR 0006: Private data stays out of this public repo

Date: 2026-12-24
Status: Accepted

## Context
This repo is public. The tracker's data is a log of private prompts and replies.

## Decision
Data lives in `~/agent-swimlanes/`. The repo holds only an empty starting page and invented sample
data. The command replaces obvious credentials with `[redacted]` before saving.

## Consequences
The history has no automatic backup or sync. Redaction works from patterns and will miss some
secrets, so a filled-in file must still be treated as private.
