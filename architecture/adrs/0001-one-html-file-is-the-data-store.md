# ADR 0001: One HTML file is the data store

Date: 2026-12-24
Status: Accepted

## Context
The dashboard must be one file that can be copied anywhere with its data inside. The data could also
be kept in JSON Lines or SQLite, with the page generated from it.

## Decision
The HTML file is the only store. Each swimlane is one JSON line inside a script tag.

## Why
A second store could disagree with the page, and copying the page would no longer copy everything.
JSON Lines keeps the data readable and recoverable with a text editor.

## Consequences
Every write rewrites the file. The target is under one second with 500 swimlanes of 40 nodes. If
long-term growth breaks that, old archived swimlanes can move to yearly files.
