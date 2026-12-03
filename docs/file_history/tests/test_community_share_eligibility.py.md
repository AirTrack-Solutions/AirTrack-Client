# File History: tests/test_community_share_eligibility.py
Journal Revision: 1
Last Updated: 2026-11-23

## Current State
Synthetic regression coverage for pool download sharing suppression.

## Known Issues / Future Work
Does not replace native installer qualification.

## Entry Log
- 2026-11-23: Before creating test: exercise actual sharing functions with temporary images and isolated Flask/service mocks. Cover embedded provenance after rename, hash fallback and stale provenance, pool-only/mixed selectors, direct pool POST rejection, missing/path/symlink exclusions. No production photos, network or DB.

- Verification: six synthetic tests pass in deployed158and162 Python/Pillow runtimes: renamed embedded pool marker, checksum-bound local provenance/stale replacement, pool-only directGET/POST refusal, mixed selector excludes pool and forgedpoolPOSTcannotenqueue, invalid/missing/symlink paths. Actual158 VH-EBE downloaded-only detail renders without share link and directsharingURL redirects back. Previous live hashes matched before writing; backups /home/airtrack/backups/pool-share-ui-20261123, web-only graceful reload. No image/DB/consent mutations or actual submissions created by QA. Recovery restore two backed-up files together and refresh web; backend duplicate protection still present.

- Added positive mixed-gallery POST regression: original photo can still enqueue after per-photo confirmation, while pool images cannot.
