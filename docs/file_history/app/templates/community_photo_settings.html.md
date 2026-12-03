# File History: app/templates/community_photo_settings.html
Journal Revision: 1
Last Updated: 2026-11-23

## Current State
Uses shared Logbook banner/background and teal community-page styling.
Community rollout in progress.

## Known Issues and Future Work
Sharing defaults off; no old collection restore.

## Entry Log

- 2026-11-22 before activation: promote qualified community source after merging current metadata and both edit handlers. Keep consent outsideSQLsync, no default network/uploads; manual own-photo confirmation or newAS_importafterconsent only. Source-preserving rollout with backups; end-to-end synthetic qualification follows.

- 2026-11-23: Trevor requests normal banner/palette for community pages in Logbook and ATC. Replaced standalone document with shared community_photo_base extending existing base/header/theme, retaining form fields, CSRF, consent wording and route links. No sharing/download behavior change. Source backup /home/trevor/docker/AirTrack/private/community-style-20261123/AirTrack-Client. Runtime verification recorded in session journal. Windows source only; existing installer unchanged.

- Verification: actual live application renders all three community templates with exactly one normal header, user theme and scoped teal styles. Live pre-change template hashes matched before deployment; backups on158 data/community-style-20261123, on162 /home/airtrack/backups/community-style-20261123 (data folder was not writable, so no permissions broadened). Refreshed Gunicorn web workers only. Jinja parsing/diff whitespace pass; no consent settings, account, submission or card-copy changes. Browser screenshot not exercised.
