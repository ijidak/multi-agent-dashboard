# ADR 0005: Python's standard library, on three operating systems

Date: 2026-12-24
Status: Accepted

## Context
The tracker must be easy for an agent to set up on macOS, Linux or Windows.

## Decision
One Python file, version 3.9 or later, with no packages to install. It runs from a clone of this
repo. GitHub Actions runs the tests on all three systems.

## Alternatives not taken
- **Shell scripts:** would need separate versions for Windows.
- **Node.js:** not always installed, and it has no built-in file lock.
- **A compiled program:** needs a build and a download for each system.

## Consequences
Windows users may have to install Python. Deleting or moving the clone breaks the hooks, which
`doctor` reports.
