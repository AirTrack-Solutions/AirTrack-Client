# File History: app/templates/aircraft_info.html
Journal Revision: 1
Last Updated: 2026-11-23

## Current State
Pool images are excluded from sharing controls; original photos remain available in mixed galleries.
Community rollout in progress.

## Known Issues and Future Work
Sharing defaults off; no old collection restore.

## Entry Log

- 2026-11-22 before activation: promote qualified community source after merging current metadata and both edit handlers. Keep consent outsideSQLsync, no default network/uploads; manual own-photo confirmation or newAS_importafterconsent only. Source-preserving rollout with backups; end-to-end synthetic qualification follows.

- 2026-11-23: Trevor requests suppressing redundant sharing of pool downloads. Detect embedded PhotoID, with hash-matched local provenance fallback; exclude them from selector, hide aircraft sharing link when no eligible original exists, and redirect direct pool-only form requests back without queuing. Mixed galleries keep original photos selectable. Existing backend rejection and ownership/consent confirmation retained. No file/image/DB mutation or repository request during eligibility checks. Backup /home/trevor/docker/AirTrack/private/pool-share-ui-20261123/AirTrack-Client. Verification follows.

- Verification: six synthetic tests pass in deployed158and162 Python/Pillow runtimes: renamed embedded pool marker, checksum-bound local provenance/stale replacement, pool-only directGET/POST refusal, mixed selector excludes pool and forgedpoolPOSTcannotenqueue, invalid/missing/symlink paths. Actual158 VH-EBE downloaded-only detail renders without share link and directsharingURL redirects back. Previous live hashes matched before writing; backups /home/airtrack/backups/pool-share-ui-20261123, web-only graceful reload. No image/DB/consent mutations or actual submissions created by QA. Recovery restore two backed-up files together and refresh web; backend duplicate protection still present.

- Added positive mixed-gallery POST regression: original photo can still enqueue after per-photo confirmation, while pool images cannot.
