# File History: tests/test_aircraft_edit_get.py
Journal Revision: 1
Last Updated: 2026-12-20

## Current State
Regression test for /aircraft/edit/<id> (aircraft_routes.edit_aircraft): GET renders the real edit_aircraft.html (header/footer partials stubbed) with the aircraft's values and selected airline; a missing aircraft redirects. Throwaway SQLite; the imported handler path is asserted.

## Entry Log
- 2026-12-20: Created with the fix for the RowMapping crash (`dict(row._mapping)` on a `.mappings()` row raised AttributeError before the form opened). 2 OK.
