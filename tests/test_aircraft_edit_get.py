"""/aircraft/edit/<id> GET renders the real edit_aircraft.html (header/footer partials stubbed) on throwaway SQLite.
Regression for the RowMapping crash (`dict(row._mapping)` on a .mappings() row). Run: python3 tests/test_aircraft_edit_get.py [app_dir]"""
import sys
import tempfile
import unittest
from pathlib import Path

APP = (Path(sys.argv.pop(1)) if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir()
       else Path(__file__).resolve().parents[1] / "app").resolve()
sys.path.insert(0, str(APP))
TMP = Path(tempfile.mkdtemp())

from flask import Flask  # noqa: E402
from jinja2 import ChoiceLoader, DictLoader, FileSystemLoader  # noqa: E402
from sqlalchemy import text  # noqa: E402

from extensions import db  # noqa: E402
import routes.aircraft_routes as AR  # noqa: E402

assert Path(AR.__file__).resolve().is_relative_to(APP), f"wrong handler: {AR.__file__}"


class EditGet(unittest.TestCase):
    def setUp(self):
        (TMP / "g.db").unlink(missing_ok=True)
        app = Flask(__name__, static_folder=str(APP / "static"))
        app.config.update(SECRET_KEY="t", SQLALCHEMY_DATABASE_URI=f"sqlite:///{TMP / 'g.db'}")
        app.jinja_loader = ChoiceLoader([DictLoader({"header.html": "", "footer.html": ""}),
                                         FileSystemLoader(str(APP / "templates"))])
        app.jinja_env.globals["csrf_token"] = lambda: "t"
        app.jinja_env.filters["airport"] = lambda v: f"[{v}]"
        db.init_app(app)
        app.register_blueprint(AR.aircraft_bp)
        self.app, self.c = app, app.test_client()
        with app.app_context():
            db.session.execute(text("CREATE TABLE airlines (AirlineID INTEGER PRIMARY KEY, AirlineName TEXT)"))
            db.session.execute(text("CREATE TABLE aircraft (AircraftID INTEGER PRIMARY KEY, Registration TEXT, FlightNumber TEXT, "
                                    "Aircraft_Type TEXT, MSN TEXT, AirlineID INTEGER, Spotted_At TEXT, Category TEXT, Country_of_Reg TEXT, "
                                    "Times_Seen INTEGER, Sightings INTEGER, Manufacture_Year INTEGER, Manufacture_Month INTEGER, "
                                    "ICAO_Address TEXT, Departure TEXT, Arrival TEXT, Notes TEXT)"))
            db.session.execute(text("INSERT INTO airlines VALUES (301,'Korean Air'),(7,'Qantas')"))
            db.session.execute(text("INSERT INTO aircraft (AircraftID, Registration, MSN, AirlineID, Departure, Manufacture_Month) "
                                    "VALUES (1,'HL8577','5678',301,'RKSI',3)"))
            db.session.commit()

    def test_get_renders_form_with_record(self):
        r = self.c.get("/aircraft/edit/1")
        self.assertEqual(r.status_code, 200, r.data[:300])
        body = r.data.decode()
        self.assertIn('value="HL8577"', body)
        self.assertIn('value="5678"', body)
        self.assertRegex(body, r'value="301"\s*selected')
        self.assertIn('name="save_mode" value="new"', body)

    def test_missing_aircraft_redirects(self):
        self.assertEqual(self.c.get("/aircraft/edit/999").status_code, 302)


if __name__ == "__main__":
    unittest.main(verbosity=1)
