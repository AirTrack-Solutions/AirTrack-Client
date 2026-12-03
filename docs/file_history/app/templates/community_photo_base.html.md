# File History: app/templates/community_photo_base.html
Journal Revision: 1
Last Updated: 2026-11-23

## Current State
Common base for community share/settings/library. Extends normal Logbook base and teal colours.

## Known Issues / Future Work
Windows installed binaries need a future rebuild to receive template source changes.

## Entry Log
- 2026-11-23: Created shared layout at Trevor request; responsive white panel/teal controls on existing user theme; no duplicate banner. Keep alerts and consent behavior. Recovery restore former page templates before removing this base.

- Verification: actual live application renders all three community templates with exactly one normal header, user theme and scoped teal styles. Live pre-change template hashes matched before deployment; backups on158 data/community-style-20261123, on162 /home/airtrack/backups/community-style-20261123 (data folder was not writable, so no permissions broadened). Refreshed Gunicorn web workers only. Jinja parsing/diff whitespace pass; no consent settings, account, submission or card-copy changes. Browser screenshot not exercised.
