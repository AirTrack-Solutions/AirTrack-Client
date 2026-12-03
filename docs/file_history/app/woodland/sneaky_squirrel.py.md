# File History — app/woodland/sneaky_squirrel.py
Journal Revision: 1
Last Updated: 2026-12-03

## Current State

The preliminary registry screen moves rejected files into the rejection directory and signals failure to the caller.

## Entry Log

- 2026-12-03 — Reconciled the pending rejection change with upstream. An empty index lock dated October 24 was moved to .git/index.lock.stale-20261203 before the fast-forward. Python parsing and temporary-file verification passed for moving the rejected file, raising the failure and skipping the importer. No live import was run. Revert the change commit to recover the previous behavior.
