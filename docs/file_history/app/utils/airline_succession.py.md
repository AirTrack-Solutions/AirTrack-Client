# File History: app/utils/airline_succession.py
Journal Revision: 1
Last Updated: 2026-12-19

## Current State
Date-effective airline succession for NEW sightings, ported from AirTrack-Logbook (AirChat 7838/7840). Rule file `app/utils/airline_successions.json`: Asiana Airlines -> Korean Air from 2026-12-17 00:00 Australia/Sydney (2026-12-16 13:00 UTC), keyed to the sighting's own time.
INACTIVE unless matched locally: the rule carries names only (no AirlineIDs, since each install has its own airlines table). It applies only where exactly one airline is named exactly 'Asiana Airlines' or 'Asiana Airlines (merged into Korean Air)' and exactly one is 'Korean Air' (case and spacing normalized; no prefix or fuzzy matching); otherwise nothing changes. Hooked paths: add aircraft, record again (flight history), edit new-flight, and /aircraft/edit/<id> new-flight. When a known predecessor aircraft is re-sighted, its open ownership period closes on the sighting date and one successor period opens, in the same transaction (idempotent). Existing flights, ownership history and aircraft identity are never rewritten. The owners insert detects whether `airline_name_snapshot` exists.

## Known Issues and Future Work
Raw SQL imports are not covered. Not deployed to any install by this change; installs receive it on their next normal update.

## Entry Log
- 2026-12-19: Created. tests/test_airline_succession.py 14 OK (run in the node158 Logbook production container's Python 3.11 / SQLAlchemy 2.0 runtime against in-memory SQLite).
- 2026-12-19 r3: identity guard tightened to exact normalized names (no prefix); near-match and mismatched-ID cases inactive. 16 tests OK. Note: aircraft_routes.edit_aircraft has the same `dict(row._mapping)` pattern that crashes before any write on SQLAlchemy 2.0 in AirTrack-Logbook; not fixed here.
- 2026-12-19 add route: the entered sighting time is converted from the app's configured timezone to UTC for the cutoff comparison (First_Sighted still stored as entered); route-level tests in tests/test_add_route_succession.py.
