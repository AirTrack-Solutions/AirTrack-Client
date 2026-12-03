# File History: app/utils/community_photo_client.py
Journal Revision: 1
Last Updated: 2026-11-22

## Current State
Community rollout in progress.

## Known Issues and Future Work
Sharing defaults off; no old collection restore.

## Entry Log

- 2026-11-22 before activation: promote qualified community source after merging current metadata and both edit handlers. Keep consent outsideSQLsync, no default network/uploads; manual own-photo confirmation or newAS_importafterconsent only. Source-preserving rollout with backups; end-to-end synthetic qualification follows.

- 2026-11-22 Windows CI portability correction:44983270821 revealed WinError32 replacing an open NamedTemporaryFile; close/fsync temporary JSON before atomic replacement. Backup blob handles also close before cleanup. No lock/consent policy relaxation. Native Windows test rerun required before release.

- 2026-11-22 follow-up nativeCI44983498998: same Windows open-handle restriction affected missing-only download temporary cleanup. Close download output before linking/cleanup; existing-image no-overwrite behavior unchanged. CI had passed11/12communitytests before this remaining failure; no installer published.

- 2026-11-22 operational account repair:162 opt-in registration returned409 same contact already registered on158. Linked same owner’s existing approved contributor credentials directly host-to-host via in-memory SSH transport; no secret output or SQLsync. Verified current162 consent and matching email first; retained local preferences.before-account-link.json recovery, preserved local consent/automatic options, remote access check active. No duplicate account or auto-approval. Multi-device self-service linking remains unimplemented.
