# File History: app/config/license.py
Journal Revision: 1
Last Updated: 2026-11-23

## Current State
Before repair: edition constructor lowercases codes but edition tables contain uppercase/mixed-case keys; paid fixtures resolve Lite.

## Known Issues / Future Work
Keep legacy codes and existing feature/activation definitions. Product identity across Workshop/billing needs separate validation.

## Entry Log
- 2026-11-23 before edit: reproduced ATP/ATF/AirTrack-Client falling back to Lite. Normalize both tables and inputs; retain existing entitlements and no licence re-signing.
