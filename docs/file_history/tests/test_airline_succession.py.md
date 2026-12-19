# File History: tests/test_airline_succession.py
Journal Revision: 1
Last Updated: 2026-12-19

## Current State
Regression tests for app/utils/airline_succession.py on in-memory SQLite (synthetic rows): name-only rule, boundary before/on/after, late-arriving sighting, unrelated airline, name guard (missing/ambiguous/foreign inactive), transition + idempotency, owners table without snapshot column, rollback. Needs SQLAlchemy.

## Entry Log
- 2026-12-19: Created (AirChat 7838/7840). 14 OK.
- 2026-12-19 r3: exact-name guard; near-match and mismatched-ID tests. 16 OK.
