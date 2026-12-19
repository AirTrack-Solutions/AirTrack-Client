"""Concurrent airline-succession transitions on a real, isolated MariaDB.
Run: SUCCESSION_TEST_MARIADB_URL=mysql+pymysql://user:pw@127.0.0.1:PORT/db python3 tests/test_succession_concurrency_mariadb.py [app_dir]
Skipped unless SUCCESSION_TEST_MARIADB_URL is set. SUCCESSION_MODULE may point at another module file (control runs).
Works for both module variants: with ensure_owners_table (Lite: no ownership history yet) or without (full schema)."""
import importlib.util
import os
import sys
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path

APP = (Path(sys.argv.pop(1)) if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir()
       else Path(__file__).resolve().parents[1] / "app").resolve()
MODULE = Path(os.environ.get("SUCCESSION_MODULE", APP / "utils" / "airline_succession.py"))
URL = os.environ.get("SUCCESSION_TEST_MARIADB_URL")

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

AT = datetime(2026, 12, 16, 13, 0, 0)


def load(path):
    spec = importlib.util.spec_from_file_location(f"succ_{abs(hash(str(path)))}", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@unittest.skipUnless(URL, "SUCCESSION_TEST_MARIADB_URL not set")
class Concurrent(unittest.TestCase):
    def setUp(self):
        self.S = load(MODULE)
        self.lite = hasattr(self.S, "ensure_owners_table")
        self.rules = self.S.load_rules(APP / "utils" / "airline_successions.json")
        self.eng = create_engine(URL, pool_size=4)
        with self.eng.begin() as c:
            for t in ("aircraft_owners", "flights", "aircraft", "airlines"):
                c.execute(text(f"DROP TABLE IF EXISTS {t}"))
            c.execute(text("CREATE TABLE airlines (AirlineID INT PRIMARY KEY, AirlineName VARCHAR(255)) ENGINE=InnoDB"))
            c.execute(text("CREATE TABLE aircraft (AircraftID INT PRIMARY KEY, AirlineID INT, Registration VARCHAR(20), "
                           "First_Sighted DATETIME) ENGINE=InnoDB"))
            c.execute(text("CREATE TABLE flights (FlightID INT AUTO_INCREMENT PRIMARY KEY, AircraftID INT, AirlineID INT, "
                           "Timestamp DATETIME) ENGINE=InnoDB"))
            c.execute(text("INSERT INTO airlines VALUES (10,'Asiana Airlines'),(20,'Korean Air'),(30,'Qantas')"))
            c.execute(text("INSERT INTO aircraft VALUES (1,10,'HL7789','2024-03-05 01:00:00'),(2,30,'VH-OQA','2025-01-01 00:00:00')"))
            if self.lite:
                self.S._owners_ready["ok"] = False
            else:
                c.execute(text("CREATE TABLE aircraft_owners (OwnerID INT AUTO_INCREMENT PRIMARY KEY, AircraftID INT NOT NULL, "
                               "AirlineID INT, airline_name_snapshot VARCHAR(255), From_Date DATE NOT NULL, To_Date DATE, "
                               "Notes VARCHAR(255)) ENGINE=InnoDB"))
                c.execute(text("INSERT INTO aircraft_owners (AircraftID, AirlineID, airline_name_snapshot, From_Date, Notes) VALUES "
                               "(1,10,'Asiana Airlines','2024-03-05','Initial operator'),(2,30,'Qantas','2025-01-01','Initial operator')"))
        if self.lite:                       # table first, so the workers race on rows, not on DDL
            with Session(self.eng) as s:
                self.S.ensure_owners_table(s)
                s.commit()

    def sighting(self, barrier, out, key, ac, hold, rollback=False):
        with Session(self.eng) as s:
            pre = s.execute(text("SELECT AirlineID FROM aircraft WHERE AircraftID = :a"), {"a": ac}).scalar()  # stale read
            barrier.wait()
            time.sleep(0 if not hold else 0.05 * (key == "b"))      # 'a' reaches the lock first
            got = self.S.apply_operator_succession(s, ac, pre, AT, self.rules)
            s.execute(text("INSERT INTO flights (AircraftID, AirlineID, Timestamp) VALUES (:ac, :a, :t)"),
                      {"ac": ac, "a": got, "t": AT})
            time.sleep(hold)
            if rollback:
                s.rollback()
                out[key] = ("rolled back", got)
            else:
                s.commit()
                out[key] = got

    def run_pair(self, rollback_first=False):
        barrier, out = threading.Barrier(3), {}
        ts = [threading.Thread(target=self.sighting, args=(barrier, out, "a", 1, 0.6, rollback_first)),
              threading.Thread(target=self.sighting, args=(barrier, out, "b", 1, 0.6)),
              threading.Thread(target=self.sighting, args=(barrier, out, "q", 2, 0.0))]   # unrelated operator
        [t.start() for t in ts]
        [t.join(30) for t in ts]
        with self.eng.connect() as c:
            owners = [tuple(r) for r in c.execute(text("SELECT AircraftID, AirlineID, From_Date, To_Date FROM aircraft_owners ORDER BY OwnerID"))]
            flights = [tuple(r) for r in c.execute(text("SELECT AircraftID, AirlineID FROM flights ORDER BY FlightID"))]
            ac = dict(tuple(r) for r in c.execute(text("SELECT AircraftID, AirlineID FROM aircraft")))
        print(f"{'lite' if self.lite else 'full'} rollback_first={rollback_first} owners={owners} flights={flights} out={out}",
              file=sys.stderr)
        return owners, flights, ac, out

    def check_common(self, owners, ac):
        a1 = [r for r in owners if r[0] == 1]
        self.assertEqual(sum(1 for r in a1 if r[1] == 20 and r[3] is None), 1, "exactly one open Korean Air period")
        self.assertEqual(sum(1 for r in a1 if r[1] == 10), 1, "exactly one Asiana period")
        self.assertTrue(all(r[3] is not None for r in a1 if r[1] == 10), "Asiana period closed")
        self.assertEqual(len(a1), 2)
        if self.lite:
            self.assertIsNone([r for r in a1 if r[1] == 10][0][2], "Lite: Asiana start unknown")
        self.assertEqual(ac, {1: 20, 2: 30}, "unrelated operator preserved")
        self.assertEqual([r for r in owners if r[0] == 2], ([] if self.lite else [(2, 30, owners[1][2], None)]))

    def test_two_stale_readers_both_commit(self):
        owners, flights, ac, out = self.run_pair()
        self.assertEqual((out["a"], out["b"], out["q"]), (20, 20, 30))
        self.assertEqual(sorted(flights), [(1, 20), (1, 20), (2, 30)], "both sightings recorded under Korean Air")
        self.check_common(owners, ac)

    def test_first_writer_rolls_back(self):
        owners, flights, ac, out = self.run_pair(rollback_first=True)
        self.assertEqual(out["a"], ("rolled back", 20))
        self.assertEqual(out["b"], 20, "second writer performs the transition after the rollback")
        self.assertEqual(sorted(flights), [(1, 20), (2, 30)])
        self.check_common(owners, ac)


if __name__ == "__main__":
    unittest.main(verbosity=1)
