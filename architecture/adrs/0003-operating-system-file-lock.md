# ADR 0003: A separate lock file held with the operating system's lock

Date: 2026-12-24
Status: Accepted

## Context
Several agents write at once. The specification asks for a separate lock file, and for an agent to
wait about ten seconds, try three times and then report back.

## Decision
Writers lock `swimlanes.lock` with the operating system's file lock (`flock` on macOS and Linux,
`msvcrt.locking` on Windows). The file existing means nothing; only the lock matters. The command
makes three attempts of up to ten seconds each, checking often, then exits with an error for the
agent to pass on. Data is written to a temporary file and swapped in with `os.replace`.

Hooks wait about two seconds, then save the change in `pending/` for the next writer.

## Why
The operating system releases the lock when a process dies, so a crashed agent can't block the
others. A plain "lock file exists" check would need rules for stale locks. A hook that waited thirty
seconds would hold up the human's prompt.
