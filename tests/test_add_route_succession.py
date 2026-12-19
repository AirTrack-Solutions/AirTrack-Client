"""Drive the real /aircraft/add route with Flask's test client on a throwaway SQLite file: the entered sighting date/time
is local to the app's configured timezone; the Asiana -> Korean Air cutoff (2026-12-17 00:00 Australia/Sydney) is
compared in UTC. Run: python3 tests/test_add_route_succession.py [app_dir]  (needs the app's Python deps)."""
import re
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path(sys.argv.pop(1) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "app").resolve()
sys.path.insert(0, str(APP))
TMP = Path(tempfile.mkdtemp())

from flask import Blueprint, Flask  # noqa: E402
from sqlalchemy import event, text  # noqa: E402

from extensions import db  # noqa: E402
from routes.add_aircraft_routes import add_aircraft_bp  # noqa: E402

SCHEMA = [
    "CREATE TABLE airlines (AirlineID INTEGER PRIMARY KEY, AirlineName TEXT, Ceased_Operations INTEGER DEFAULT 0)",
    "CREATE TABLE aircraft (AircraftID INTEGER PRIMARY KEY AUTOINCREMENT, AirlineID INTEGER, Registration TEXT, FlightNumber TEXT, "
    "Aircraft_Type TEXT, MSN TEXT, Category TEXT, Country_of_Reg TEXT, Manufacture_Year INTEGER, Manufacture_Month INTEGER, "
    "ICAO_Address TEXT, Spotted_At TEXT, Notes TEXT, Departure TEXT, Arrival TEXT, First_Sighted TEXT, Aircraft_Updated TEXT, "
    "Times_Seen INTEGER, Sightings INTEGER, Aircraft_Image TEXT)",
    "CREATE TABLE flights (FlightID INTEGER PRIMARY KEY AUTOINCREMENT, AircraftID INTEGER, AirlineID INTEGER, FlightNumber TEXT, "
    "Registration TEXT, MSN TEXT, Aircraft_Type TEXT, Times_Seen INTEGER, Departure TEXT, Arrival TEXT, Country_of_Reg TEXT, "
    "Timestamp TEXT, Spotted_At TEXT, Notes TEXT)",
    "CREATE TABLE aircraft_owners (OwnerID INTEGER PRIMARY KEY AUTOINCREMENT, AircraftID INTEGER, AirlineID INTEGER, "
    "airline_name_snapshot TEXT, From_Date DATE, To_Date DATE, Notes TEXT)",
    "CREATE TABLE app_settings (SettingKey TEXT PRIMARY KEY, SettingValue TEXT)",
    "CREATE TABLE settings (id INTEGER PRIMARY KEY, show_disclaimer INTEGER)",
    "CREATE TABLE airports (ICAO TEXT, AirportName TEXT)",
]


def make_app():
    app = Flask(__name__, template_folder=str(APP / "templates"))
    app.config.update(SECRET_KEY="t", SQLALCHEMY_DATABASE_URI=f"sqlite:///{TMP / 'add.db'}", WTF_CSRF_ENABLED=False)
    db.init_app(app)
    app.register_blueprint(add_aircraft_bp)
    stub = Blueprint("aircraft", __name__)
    stub.add_url_rule("/aircraft_table", "aircraft_table", lambda: "ok")
    app.register_blueprint(stub)
    with app.app_context():
        @event.listens_for(db.engine, "before_cursor_execute", retval=True)
        def _mysql_to_sqlite(conn, cursor, statement, params, context, executemany):  # test shim only
            return re.sub(r"LAST_INSERT_ID\(\)", "last_insert_rowid()", statement), params
    return app


class AddRouteCutoff(unittest.TestCase):
    def setUp(self):
        (TMP / "add.db").unlink(missing_ok=True)
        self.app = make_app()
        self.c = self.app.test_client()
        with self.app.app_context():
            for st in SCHEMA:
                db.session.execute(text(st))
            db.session.execute(text("INSERT INTO airlines (AirlineID, AirlineName) VALUES "
                                    "(10,'Asiana Airlines'),(20,'Korean Air'),(30,'Qantas')"))
            db.session.commit()
        self.n = 0

    def tz(self, name):
        with self.app.app_context():
            db.session.execute(text("DELETE FROM app_settings"))
            db.session.execute(text("INSERT INTO app_settings VALUES ('timezone', :t)"), {"t": name})
            db.session.commit()

    def add(self, airline, date, time):
        self.n += 1
        reg = f"HL{7000 + self.n}"
        r = self.c.post("/aircraft/add", data={"Registration": reg, "AirlineID": str(airline),
                                               "Sighting_Date": date, "Sighting_Time": time})
        self.assertEqual(r.status_code, 302, r.data[:400])
        with self.app.app_context():
            ac = db.session.execute(text("SELECT AircraftID, AirlineID, First_Sighted FROM aircraft WHERE Registration=:r"),
                                    {"r": reg}).one()
            fl = db.session.execute(text("SELECT AirlineID FROM flights WHERE AircraftID=:a"), {"a": ac[0]}).scalar()
            ow = db.session.execute(text("SELECT AirlineID FROM aircraft_owners WHERE AircraftID=:a"), {"a": ac[0]}).scalar()
        self.assertEqual(str(ac[2])[:16], f"{date} {time}", "First_Sighted stored as entered")
        return ac[1], fl, ow

    def test_sydney_install_before_on_after(self):
        self.tz("Australia/Sydney")
        self.assertEqual(self.add(10, "2026-12-16", "23:59"), (10, 10, 10), "before: Asiana")
        self.assertEqual(self.add(10, "2026-12-17", "00:00"), (20, 20, 20), "on: Korean Air")
        self.assertEqual(self.add(10, "2026-12-18", "09:30"), (20, 20, 20), "after: Korean Air")
        self.assertEqual(self.add(10, "2026-11-30", "12:00"), (10, 10, 10), "late-entered old sighting: Asiana")

    def test_other_timezone_uses_the_same_instant(self):
        self.tz("Asia/Seoul")                     # UTC+9: cutoff 2026-12-16 13:00Z == 22:00 Seoul on the 16th
        self.assertEqual(self.add(10, "2026-12-16", "21:59")[0], 10)
        self.assertEqual(self.add(10, "2026-12-16", "22:00")[0], 20)
        self.tz("UTC")
        self.assertEqual(self.add(10, "2026-12-16", "12:59")[0], 10)
        self.assertEqual(self.add(10, "2026-12-16", "13:00")[0], 20)

    def test_unrelated_and_korean_air_unchanged(self):
        self.tz("Australia/Sydney")
        self.assertEqual(self.add(30, "2026-12-18", "09:30"), (30, 30, 30))
        self.assertEqual(self.add(20, "2026-12-18", "09:30"), (20, 20, 20))

    def test_names_not_matched_rule_inactive(self):
        self.tz("Australia/Sydney")
        with self.app.app_context():
            db.session.execute(text("UPDATE airlines SET AirlineName='Asiana Airlines Cargo' WHERE AirlineID=10"))
            db.session.commit()
        self.assertEqual(self.add(10, "2026-12-18", "09:30"), (10, 10, 10))


if __name__ == "__main__":
    unittest.main(verbosity=1)
