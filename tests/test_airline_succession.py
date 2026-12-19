"""Asiana -> Korean Air succession (AirChat 7838). Run: python3 tests/test_airline_succession.py [app_dir] (needs SQLAlchemy;
default app_dir = this repo's app/).
In-memory SQLite stands in for MariaDB (same simple SELECT/UPDATE/INSERT); no production data is touched."""
import importlib.util
import json
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

APP = (Path(sys.argv.pop(1)) if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir()
       else Path(__file__).resolve().parents[1] / "app").resolve()
sys.path.insert(0, str(APP))
spec = importlib.util.spec_from_file_location("airline_succession", APP / "utils" / "airline_succession.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

RULES_FILE = APP / "utils" / "airline_successions.json"
assert S.DATA_FILE == RULES_FILE.resolve(), S.DATA_FILE
RULE_IDS = json.loads(RULES_FILE.read_text())["successions"][0]["predecessor_id"] is not None
NAMES_A = frozenset({"asiana airlines", "asiana airlines (merged into korean air)"})
NAMES_K = frozenset({"korean air"})
CUT = datetime(2026, 12, 16, 13, 0, 0)          # 2026-12-17 00:00 AEDT (UTC+11) == 2026-12-16 13:00 UTC


def db():
    eng = create_engine("sqlite://")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE airlines (AirlineID INTEGER PRIMARY KEY, AirlineName TEXT)"))
        c.execute(text("CREATE TABLE aircraft (AircraftID INTEGER PRIMARY KEY, Registration TEXT, MSN TEXT, "
                       "ICAO_Address TEXT, AirlineID INTEGER, First_Sighted TEXT, Times_Seen INTEGER)"))
        c.execute(text("CREATE TABLE aircraft_owners (OwnerID INTEGER PRIMARY KEY AUTOINCREMENT, AircraftID INTEGER, "
                       "AirlineID INTEGER, airline_name_snapshot TEXT, From_Date DATE, To_Date DATE, Notes TEXT)"))
        c.execute(text("INSERT INTO airlines VALUES (293,'Asiana Airlines (merged into Korean Air)'),(301,'Korean Air'),"
                       "(7,'Qantas')"))
        c.execute(text("INSERT INTO aircraft VALUES (1,'HL7789','1234','71BE01',293,'2024-01-01 00:00:00',5),"
                       "(2,'HL8577','5678','71C001',301,'2025-01-01 00:00:00',3),(3,'VH-OQA','14','7C4EE1',7,NULL,1)"))
        c.execute(text("INSERT INTO aircraft_owners (AircraftID,AirlineID,airline_name_snapshot,From_Date,To_Date,Notes) "
                       "VALUES (1,293,'Asiana Airlines','2024-01-01',NULL,'Initial operator at time of add'),"
                       "(1,7,'Old lessor','2020-01-01','2023-12-31','history')"))
    return eng


def owners(s, ac):
    return [tuple(r) for r in s.execute(text("SELECT AirlineID, airline_name_snapshot, From_Date, To_Date FROM "
                                             "aircraft_owners WHERE AircraftID=:a ORDER BY OwnerID"), {"a": ac})]


class TestRules(unittest.TestCase):
    def test_r1_production_rule_file(self):
        rules = S.load_rules(RULES_FILE)
        ids = (293, 301) if RULE_IDS else (None, None)
        self.assertEqual(rules, (ids + (CUT, date(2026, 12, 17), NAMES_A, NAMES_K),))

    def setUp(self):
        self.s = Session(db())

    def tearDown(self):
        self.s.close()

    def test_r2_boundary_by_event_time(self):
        r = S.load_rules(RULES_FILE)
        self.assertEqual(S.resolve_airline_id(293, datetime(2026, 12, 16, 12, 59, 59), r, self.s), 293)   # 23:59:59 local 16th
        self.assertEqual(S.resolve_airline_id(293, CUT, r, self.s), 301)                                   # 00:00:00 local 17th
        self.assertEqual(S.resolve_airline_id(293, datetime(2026, 12, 19, 5, 0), r, self.s), 301)
        self.assertEqual(S.resolve_airline_id(293, datetime(2026, 11, 1), r, self.s), 293, "late-arriving pre-merger sighting")

    def test_r3_unrelated_none_and_chain_cycle_safe(self):
        r = S.load_rules(RULES_FILE)
        for aid in (301, 7, None):
            self.assertEqual(S.resolve_airline_id(aid, datetime(2027, 1, 1), r, self.s), aid)
        self.assertIsNone(S.resolve_airline_id(None, None, r, self.s))
        chain = ((1, 2, CUT, None, frozenset(), frozenset()), (2, 3, CUT, None, frozenset(), frozenset()), (3, 1, CUT, None, frozenset(), frozenset()))
        self.assertEqual(S.resolve_airline_id(1, datetime(2027, 1, 1), chain), 3)

    def test_r4_missing_or_bad_file_means_no_rules(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            self.assertEqual(S.load_rules(p), ())
            p.write_text("{not json")
            self.assertEqual(S.load_rules(p), ())
            p.write_text(json.dumps({"successions": [{"predecessor_id": 5, "successor_id": 5,
                                                      "effective_local_date": "2026-01-01", "timezone": "UTC"}]}))
            self.assertEqual(S.load_rules(p), ())


class TestNameGuard(unittest.TestCase):
    """Independent databases: the rule is active only where the local airline names match."""
    def setUp(self):
        self.eng = db()
        self.rules = S.load_rules(RULES_FILE)
        self.after = datetime(2026, 12, 19, 5, 0)

    def test_g1_matching_names_active(self):
        with Session(self.eng) as s:
            self.assertEqual(S.local_rules(self.rules, s), ((293, 301, CUT),))

    def test_g2_foreign_ids_inactive(self):
        with Session(self.eng) as s:
            s.execute(text("UPDATE airlines SET AirlineName='Qatar Airways' WHERE AirlineID=293"))
            self.assertEqual(S.local_rules(self.rules, s), ())
            self.assertEqual(S.apply_operator_succession(s, 1, 293, self.after, self.rules), 293)
            self.assertEqual(len(owners(s, 1)), 2)
            s.execute(text("UPDATE airlines SET AirlineName='Asiana Airlines' WHERE AirlineID=293"))
            s.execute(text("UPDATE airlines SET AirlineName='Kenya Airways' WHERE AirlineID=301"))
            self.assertEqual(S.resolve_airline_id(293, self.after, self.rules, s), 293)

    def test_g3_name_only_rule_resolves_locally(self):
        rule = ((None, None, CUT, None, NAMES_A, NAMES_K),)
        with Session(self.eng) as s:
            s.execute(text("INSERT INTO airlines VALUES (55,'ASIANA AIRLINES'),(56,' korean air ')"))
            s.execute(text("DELETE FROM airlines WHERE AirlineID IN (293,301)"))
            self.assertEqual(S.local_rules(rule, s), ((55, 56, CUT),))
            self.assertEqual(S.resolve_airline_id(55, self.after, rule, s), 56)

    def test_g4_ambiguous_or_missing_inactive(self):
        rule = ((None, None, CUT, None, NAMES_A, NAMES_K),)
        with Session(self.eng) as s:
            s.execute(text("INSERT INTO airlines VALUES (56,'Korean Air')"))      # two Korean Air rows
            self.assertEqual(S.local_rules(rule, s), ())
            s.execute(text("DELETE FROM airlines WHERE AirlineID IN (56,301)"))   # none
            self.assertEqual(S.local_rules(rule, s), ())
        self.assertEqual(S.local_rules(rule, None), (), "no database -> inactive")

    def test_g5_near_match_names_inactive(self):
        with Session(self.eng) as s:
            for pred_name, succ_name in (("Asiana Airlines Cargo", "Korean Air"), ("Asiana", "Korean Air"),
                                         ("Asiana Airlines", "Korean Air Cargo"), ("Asiana Airlines", "Korean Airlines")):
                s.execute(text("UPDATE airlines SET AirlineName=:a WHERE AirlineID=293"), {"a": pred_name})
                s.execute(text("UPDATE airlines SET AirlineName=:k WHERE AirlineID=301"), {"k": succ_name})
                self.assertEqual(S.local_rules(self.rules, s), (), (pred_name, succ_name))
            s.execute(text("UPDATE airlines SET AirlineName='  asiana   AIRLINES ' WHERE AirlineID=293"))
            s.execute(text("UPDATE airlines SET AirlineName='KOREAN AIR' WHERE AirlineID=301"))
            self.assertEqual(S.local_rules(self.rules, s), ((293, 301, CUT),), "normalized exact match")

    def test_g6_mismatched_ids_inactive(self):
        rule = ((293, 301, CUT, None, NAMES_A, NAMES_K),)
        with Session(self.eng) as s:
            s.execute(text("UPDATE airlines SET AirlineName='Korean Air' WHERE AirlineID=293"))
            s.execute(text("UPDATE airlines SET AirlineName='Asiana Airlines' WHERE AirlineID=301"))
            self.assertEqual(S.local_rules(rule, s), (), "swapped ids")
            s.execute(text("UPDATE airlines SET AirlineName='Asiana Airlines' WHERE AirlineID=293"))
            s.execute(text("DELETE FROM airlines WHERE AirlineID=301"))
            s.execute(text("INSERT INTO airlines VALUES (999,'Korean Air')"))
            self.assertEqual(S.local_rules(rule, s), (), "successor id absent locally")
            self.assertEqual(S.apply_operator_succession(s, 1, 293, self.after, rule), 293)


class TestAircraftRoutesHook(unittest.TestCase):
    def test_h1_aircraft_routes_new_flight_hooked(self):
        src = (APP / "routes" / "aircraft_routes.py").read_text()
        i = src.index('def edit_aircraft(aircraft_id: int)')
        body = src[i:]
        hook = body.index('apply_operator_succession(db.session, aircraft_id, airline_id, now_utc)')
        self.assertLess(hook, body.index("UPDATE aircraft SET"))
        self.assertLess(hook, body.index("INSERT INTO flights"))
        self.assertIn('resolve_airline_id(airline_id, now_utc)', body)
        for f in ("add_aircraft_routes.py", "edit_aircraft_routes.py", "flight_history_routes.py"):
            self.assertIn("utils.airline_succession import", (APP / "routes" / f).read_text(), f)


class TestTransition(unittest.TestCase):
    def setUp(self):
        self.eng = db()
        self.rules = S.load_rules(RULES_FILE)

    def test_t1_post_merger_sighting_of_known_asiana_aircraft(self):
        with Session(self.eng) as s:
            got = S.apply_operator_succession(s, 1, 293, datetime(2026, 12, 19, 5, 0), self.rules)
            s.commit()
            self.assertEqual(got, 301)
            o = owners(s, 1)
            self.assertEqual(o[0][:2], (293, "Asiana Airlines"), "old snapshot kept")
            self.assertEqual(str(o[0][3]), "2026-12-19", "old interval closed on the event's Sydney date")
            self.assertEqual(o[1], (7, "Old lessor", "2020-01-01", "2023-12-31"), "older history untouched")
            self.assertEqual((o[2][0], o[2][1], str(o[2][2]), o[2][3]), (301, "Korean Air", "2026-12-19", None))
            ac = s.execute(text("SELECT AirlineID, Registration, MSN, ICAO_Address, First_Sighted, Times_Seen "
                                "FROM aircraft WHERE AircraftID=1")).one()
            self.assertEqual(tuple(ac), (301, "HL7789", "1234", "71BE01", "2024-01-01 00:00:00", 5), "identity kept")

    def test_t2_repeat_receipt_is_idempotent(self):
        with Session(self.eng) as s:
            S.apply_operator_succession(s, 1, 293, datetime(2026, 12, 19, 5, 0), self.rules)
            again = S.apply_operator_succession(s, 1, 301, datetime(2026, 12, 19, 6, 0), self.rules)
            twice = S.apply_operator_succession(s, 1, 293, datetime(2026, 12, 19, 7, 0), self.rules)  # stale caller
            s.commit()
            self.assertEqual((again, twice), (301, 301))
            o = owners(s, 1)
            self.assertEqual(sum(1 for r in o if r[0] == 301 and r[3] is None), 1, "one open successor period")
            self.assertEqual(len(o), 3)

    def test_t3_pre_merger_korean_air_and_unrelated_unchanged(self):
        with Session(self.eng) as s:
            before = {a: owners(s, a) for a in (1, 2, 3)}
            self.assertEqual(S.apply_operator_succession(s, 1, 293, datetime(2026, 12, 16, 12, 59, 59), self.rules), 293)
            self.assertEqual(S.apply_operator_succession(s, 2, 301, datetime(2026, 12, 19), self.rules), 301)
            self.assertEqual(S.apply_operator_succession(s, 3, 7, datetime(2026, 12, 19), self.rules), 7)
            self.assertEqual(S.apply_operator_succession(s, 3, None, datetime(2026, 12, 19), self.rules), None)
            s.commit()
            self.assertEqual({a: owners(s, a) for a in (1, 2, 3)}, before)

    def test_t5_owners_table_without_snapshot_column(self):
        """Mac-shaped aircraft_owners (no airline_name_snapshot): transition still works."""
        with Session(self.eng) as s:
            s.execute(text("CREATE TABLE o2 AS SELECT OwnerID, AircraftID, AirlineID, From_Date, To_Date, Notes FROM aircraft_owners"))
            s.execute(text("DROP TABLE aircraft_owners"))
            s.execute(text("CREATE TABLE aircraft_owners (OwnerID INTEGER PRIMARY KEY AUTOINCREMENT, AircraftID INTEGER, "
                           "AirlineID INTEGER, From_Date DATE, To_Date DATE, Notes TEXT)"))
            s.execute(text("INSERT INTO aircraft_owners SELECT * FROM o2"))
            self.assertEqual(S.apply_operator_succession(s, 1, 293, datetime(2026, 12, 19, 5, 0), self.rules), 301)
            s.commit()
            rows = [tuple(r) for r in s.execute(text("SELECT AirlineID, To_Date FROM aircraft_owners WHERE AircraftID=1 ORDER BY OwnerID"))]
            self.assertEqual([(r[0], str(r[1]) if r[1] else None) for r in rows],
                             [(293, "2026-12-19"), (7, "2023-12-31"), (301, None)])

    def test_t4_failure_in_transaction_rolls_back_everything(self):
        with Session(self.eng) as s:
            S.apply_operator_succession(s, 1, 293, datetime(2026, 12, 19, 5, 0), self.rules)
            try:
                s.execute(text("INSERT INTO no_such_table VALUES (1)"))      # a later failure in the same request
            except Exception:
                s.rollback()
            self.assertEqual(s.execute(text("SELECT AirlineID FROM aircraft WHERE AircraftID=1")).scalar(), 293)
            self.assertEqual(len(owners(s, 1)), 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
