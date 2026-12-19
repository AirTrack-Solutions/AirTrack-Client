# File History: tests/test_add_route_succession.py
Journal Revision: 1
Last Updated: 2026-12-19

## Current State
Drives the real /aircraft/add route with Flask's test client on a throwaway SQLite file (a test-only shim maps MySQL LAST_INSERT_ID() to SQLite). The entered Sighting_Date/Time is local to the app's configured timezone (app_settings 'timezone'). The Asiana -> Korean Air cutoff (2026-12-17 00:00 Australia/Sydney = 2026-12-16 13:00 UTC) is compared in UTC; First_Sighted stays stored as entered. Cases: Sydney before/on/after plus a late-entered old sighting; Seoul and UTC installs at the same instant; unrelated airline and Korean Air unchanged; near-match name leaves the rule inactive.

## Entry Log
- 2026-12-19: Created (AirChat 7853). 4 OK.
- 2026-12-19 harness hardened: an app-dir argument counts only if it is an existing directory; asserts the imported /aircraft/add handler path and full SHA-256 (EXPECT_ADD_SHA). Added missing/invalid-timezone UTC fallback and no-date pinned-clock (now_utc, no second conversion) cases. 6 OK in node158 runtime, handler hash verified.
