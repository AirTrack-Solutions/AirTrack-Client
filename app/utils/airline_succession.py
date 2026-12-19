# AirTrack Logbook: date-effective airline succession for NEW sightings (Trevor via AirChat 7838, 2026-12-19).
#
# A succession says: sightings of `predecessor_id` whose EVENT time (the sighting time, not the time it was received)
# falls on or after 00:00 local time (`timezone`) on `effective_local_date` are recorded under `successor_id`.
# Late-arriving sightings dated before the cutoff keep the predecessor. Existing flights, ownership periods/snapshots
# and aircraft identity are never rewritten here; the only write is one ownership transition for an aircraft that is
# observed after the cutoff while still on the predecessor (same shape as the edit form's operator change).
# Metadata: app/utils/airline_successions.json (versioned with this module). Identity guard: each rule lists the EXACT
# airline names allowed on each side (normalized: case-insensitive, trimmed, inner whitespace collapsed); no prefix or
# fuzzy matching, no network, no models.
from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import text

log = logging.getLogger(__name__)
DATA_FILE = Path(__file__).resolve().parent / "airline_successions.json"
SUCCESSION_NOTE = "Operator updated: airline succession ({pred} -> {succ}, effective {date})"
_cache = {"key": None, "rules": ()}


def _norm(name):
    return " ".join(str(name or "").split()).casefold()


def load_rules(path=DATA_FILE):
    """-> tuple of (predecessor_id, successor_id, cutoff_utc_naive, effective_date, predecessor_names, successor_names).
    Names are frozensets of normalized exact names; IDs may be None (then found by exact name in the local database).
    Cached by path + mtime. A missing or invalid file yields no rules (ingestion continues as before) and is logged."""
    try:
        key = (str(path), path.stat().st_mtime_ns)
    except OSError:
        return ()
    if _cache["key"] == key:
        return _cache["rules"]
    rules = []
    try:
        for r in json.loads(path.read_text(encoding="utf-8")).get("successions", []):
            pred = int(r["predecessor_id"]) if r.get("predecessor_id") is not None else None
            succ = int(r["successor_id"]) if r.get("successor_id") is not None else None
            pnames = frozenset(_norm(n) for n in r.get("predecessor_names", []) if _norm(n))
            snames = frozenset(_norm(n) for n in r.get("successor_names", []) if _norm(n))
            eff = date.fromisoformat(r["effective_local_date"])
            tz = ZoneInfo(r["timezone"])
            cutoff = datetime.combine(eff, time(0, 0), tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)
            if (pred is None and not pnames) or (succ is None and not snames):
                raise ValueError("each side needs an id or names")
            if pred is not None and pred == succ:
                continue
            rules.append((pred, succ, cutoff, eff, pnames, snames))
    except Exception:  # noqa: BLE001
        log.exception("airline_successions.json invalid: no successions applied")
        rules = []
    _cache.update(key=key, rules=tuple(rules))
    return _cache["rules"]


def _default_session():
    try:
        from extensions import db  # app runtime
        return db.session
    except Exception:  # noqa: BLE001
        return None


def local_rules(rules=None, session=None):
    """Rules ACTIVE in this database: (pred_id, succ_id, cutoff). A side with names must match the local airlines row
    EXACTLY (normalized); a side without an id is looked up by those names and must match exactly one row. Anything
    unmatched -> the rule is inactive here (independent databases never apply foreign IDs or similar names)."""
    rules = load_rules() if rules is None else rules
    if not rules:
        return ()
    if any(r[4] or r[5] for r in rules):
        session = session if session is not None else _default_session()
    out = []
    for pred, succ, cutoff, _eff, pnames, snames in rules:
        try:
            pred = _match(session, pred, pnames)
            succ = _match(session, succ, snames)
        except Exception:  # noqa: BLE001
            log.exception("airline succession name check failed: rule inactive")
            continue
        if pred is not None and succ is not None and pred != succ:
            out.append((pred, succ, cutoff))
    return tuple(out)


def _match(session, airline_id, names):
    if not names:
        return airline_id
    if session is None:
        return None
    if airline_id is not None:
        got = session.execute(text("SELECT AirlineName FROM airlines WHERE AirlineID = :id"), {"id": airline_id}).scalar()
        return airline_id if _norm(got) in names else None
    words = {n.split(" ")[0] for n in names}
    found = set()
    for w in words:
        rows = session.execute(text("SELECT AirlineID, AirlineName FROM airlines WHERE LOWER(AirlineName) LIKE :w"),
                               {"w": "%" + w.replace("%", "").replace("_", "") + "%"}).fetchall()
        found.update(r[0] for r in rows if _norm(r[1]) in names)
    return next(iter(found)) if len(found) == 1 else None


def resolve_airline_id(airline_id, event_utc, rules=None, session=None):
    """The airline a sighting of `airline_id` at `event_utc` (naive UTC, as stored) belongs to. Follows chains;
    cycle-safe. None / unknown / pre-cutoff / rule not matched locally -> unchanged."""
    if airline_id is None or event_utc is None:
        return airline_id
    rules = local_rules(rules, session)
    seen = {airline_id}
    current = airline_id
    for _ in range(8):
        nxt = next((succ for pred, succ, cutoff in rules if pred == current and event_utc >= cutoff), None)
        if nxt is None or nxt in seen:
            break
        seen.add(nxt)
        current = nxt
    return current


def event_local_date(event_utc, tz="Australia/Sydney"):
    return event_utc.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(tz)).date()


def apply_operator_succession(session, aircraft_id, current_airline_id, event_utc, rules=None):
    """For an aircraft observed at `event_utc` whose current operator has a succession in effect: close its open
    ownership period of the predecessor, open one for the successor (unless already open) and set aircraft.AirlineID.
    Uses the caller's transaction (no commit). Idempotent. -> the airline id the sighting should be recorded under."""
    target = resolve_airline_id(current_airline_id, event_utc, rules, session)
    if target == current_airline_id or target is None:
        return current_airline_id
    # Serialize concurrent sightings of the same aircraft: lock its row and re-read the operator in this write
    # transaction (a locking read sees the latest committed value). If another request already moved it (or the caller's
    # value is stale), record this sighting under the airline it has now and write nothing here.
    lock = "" if session.get_bind().dialect.name == "sqlite" else " FOR UPDATE"
    locked = session.execute(text("SELECT AirlineID FROM aircraft WHERE AircraftID = :ac" + lock),
                             {"ac": aircraft_id}).scalar()
    if locked != current_airline_id:
        return resolve_airline_id(locked, event_utc, rules, session)
    day = event_local_date(event_utc)
    session.execute(text("UPDATE aircraft_owners SET To_Date = :d WHERE AircraftID = :ac AND AirlineID = :old "
                         "AND To_Date IS NULL"), {"d": day, "ac": aircraft_id, "old": current_airline_id})
    already = session.execute(text("SELECT COUNT(*) FROM aircraft_owners WHERE AircraftID = :ac AND AirlineID = :new "
                                   "AND To_Date IS NULL"), {"ac": aircraft_id, "new": target}).scalar()
    if not already:
        params = {"ac": aircraft_id, "al": target, "fd": day,
                  "notes": SUCCESSION_NOTE.format(pred=current_airline_id, succ=target, date=day.isoformat())}
        # Platform schemas differ: some aircraft_owners tables have no airline_name_snapshot column (e.g. Mac).
        cols = {c.lower() for c in session.execute(text("SELECT * FROM aircraft_owners WHERE 1 = 0")).keys()}
        if "airline_name_snapshot" in cols:
            params["snap"] = session.execute(text("SELECT AirlineName FROM airlines WHERE AirlineID = :id"),
                                             {"id": target}).scalar()
            session.execute(text("INSERT INTO aircraft_owners (AircraftID, AirlineID, airline_name_snapshot, From_Date, "
                                 "Notes) VALUES (:ac, :al, :snap, :fd, :notes)"), params)
        else:
            session.execute(text("INSERT INTO aircraft_owners (AircraftID, AirlineID, From_Date, Notes) "
                                 "VALUES (:ac, :al, :fd, :notes)"), params)
    session.execute(text("UPDATE aircraft SET AirlineID = :new WHERE AircraftID = :ac AND AirlineID = :old"),
                    {"new": target, "ac": aircraft_id, "old": current_airline_id})
    log.info("airline succession applied: aircraft %s %s -> %s (%s)", aircraft_id, current_airline_id, target, day)
    return target
