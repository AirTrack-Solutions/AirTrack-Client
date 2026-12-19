# AirTrack 1.0.0
# Copyright (c) 2025 Trevor ('Subhuti'). All rights reserved.
# SPDX-License-Identifier: LicenseRef-AirTrack-Proprietary-NC

import logging

import os

import shutil

from datetime import date, datetime

from math import ceil

from typing import Any

from extensions import db
from utils.airline_succession import apply_operator_succession, resolve_airline_id

from flask import (
    Blueprint,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from pathlib import Path

from sqlalchemy import text

from werkzeug.utils import secure_filename

from utils.country_flags import get_country_flag

from utils.settings_utils import get_current_theme, load_settings

# ---------------------------------------------------------------------------
# Time-zone helper (fallback if utils missing)
# ---------------------------------------------------------------------------
from utils.settings_utils import convert_to_local, format_display_dt


logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Blueprint Setup
# ---------------------------------------------------------------------------
UPLOAD_SUBFOLDER: str = os.path.join('uploads', 'aircraft')
MAX_IMAGES_PER_AIRCRAFT = 5

aircraft_bp = Blueprint('aircraft', __name__, url_prefix='/aircraft')

MONTH_NAMES = [
    '', 'January', 'February', 'March', 'April', 'May', 'June',
    'July', 'August', 'September', 'October', 'November', 'December'
]


# ---------------------------------------------------------------------------
# Aircraft List – /aircraft/
# ---------------------------------------------------------------------------
@aircraft_bp.route('')

def aircraft_table():
    """Paginated, filterable aircraft table."""
    page = request.args.get("page", 1, type=int)
    per_page = 10
    offset = (page - 1) * per_page

    airline_id = request.args.get("airlineID", type=int)
    reg_filter = request.args.get("registration", "").strip().upper()

    filters = []
    params: dict[str, Any] = {"limit": per_page, "offset": offset}

    if airline_id:
        filters.append("ac.AirlineID = :airlineID")
        params["airlineID"] = airline_id

    if reg_filter:
        filters.append("UPPER(ac.Registration) LIKE :registration")
        params["registration"] = f"%{reg_filter}%"

    where_clause = "WHERE " + " AND ".join(filters) if filters else ""

    total = (
        db.session.execute(
            text(f"SELECT COUNT(*) FROM aircraft ac {where_clause}"),
            params,
        ).scalar()
        or 0
    )
    total_pages = max(1, ceil(total / per_page))

    rows = db.session.execute(
        text(
            f"""
            SELECT ac.AircraftID, ac.Registration,
                COALESCE(lf.FlightNumber, ac.FlightNumber) AS FlightNumber,
                ac.Aircraft_Type,
                COALESCE(lf.Departure, ac.Departure) AS Departure,
                COALESCE(lf.Arrival, ac.Arrival) AS Arrival,
                ac.Spotted_At, ac.Country_of_Reg, ac.First_Sighted,
                ac.Aircraft_Updated, ac.Aircraft_Image,
                al.AirlineName,
                (SELECT COUNT(*) FROM flights f WHERE f.AircraftID = ac.AircraftID) AS Times_Seen
            FROM aircraft ac
            LEFT JOIN airlines al ON ac.AirlineID = al.AirlineID
            LEFT JOIN (
                SELECT AircraftID, FlightNumber, Departure, Arrival
                FROM flights
                WHERE (AircraftID, Timestamp) IN (
                    SELECT AircraftID, MAX(Timestamp)
                    FROM flights
                    GROUP BY AircraftID
                )
            ) lf ON ac.AircraftID = lf.AircraftID
            {where_clause}
            ORDER BY ac.Aircraft_Updated DESC
            LIMIT :limit OFFSET :offset
            """
        ),
        params,
    ).fetchall()

    aircraft_list = []

    for row in rows:
        ac = dict(row._mapping)

        for fld in ("First_Sighted", "Aircraft_Updated"):
            dt = ac.get(fld)
            if isinstance(dt, date) and not isinstance(dt, datetime):
                dt = datetime.combine(dt, datetime.min.time())
            ac[f"{fld}_Display"] = format_display_dt(dt)

        ac["Country_Flag"] = get_country_flag(ac.get("Country_of_Reg"))

        if ac.get("Aircraft_Image"):
            ac["Image_URL"] = url_for(
                "static",
                filename=os.path.join(UPLOAD_SUBFOLDER, ac["Aircraft_Image"]),
            )

        aircraft_list.append(ac)

    block_size = 10
    block_start = ((page - 1) // block_size) * block_size + 1
    block_end = min(block_start + block_size - 1, total_pages)
    prev_block = block_start - 1 if block_start > 1 else None
    next_block = block_end + 1 if block_end < total_pages else None

    return render_template(
        "aircraft_table.html",
        aircraft_list=aircraft_list,
        current_page=page,
        total_pages=total_pages,
        start_page=block_start,
        end_page=block_end,
        prev_block_page=prev_block,
        next_block_page=next_block,
        selected_airline_id=airline_id,
        selected_registration=reg_filter,
    )


# ---------------------------------------------------------------------------
# Aircraft Detail – /aircraft/aircraft_info/<id>
# ---------------------------------------------------------------------------
@aircraft_bp.route("/aircraft_info/<int:aircraft_id>", endpoint="aircraft_info")

def aircraft_info(aircraft_id):
    per_page = 10
    page = request.args.get("page", 1, type=int)

    row = db.session.execute(
        text(
            """
            SELECT ac.*, al.AirlineName, ac.Aircraft_Image,
                dap.AirportName AS DepartureName,
                dap.municipality AS DepartureCity,
                arp.AirportName AS ArrivalName,
                arp.municipality AS ArrivalCity
            FROM aircraft ac
            LEFT JOIN airlines al ON ac.AirlineID = al.AirlineID
            LEFT JOIN airports dap
                ON UPPER(TRIM(ac.Departure)) COLLATE utf8mb4_uca1400_ai_ci
                = UPPER(TRIM(dap.ICAO))     COLLATE utf8mb4_uca1400_ai_ci
            LEFT JOIN airports arp
                ON UPPER(TRIM(ac.Arrival))   COLLATE utf8mb4_uca1400_ai_ci
                = UPPER(TRIM(arp.ICAO))     COLLATE utf8mb4_uca1400_ai_ci
            WHERE ac.AircraftID = :id
            """
        ),
        {"id": aircraft_id},
    ).fetchone()

    if not row:
        flash("Aircraft not found.", "danger")
        return redirect(url_for("aircraft.aircraft_table"))

    aircraft = dict(row._mapping)

    # --------------------------------------------------
    # CASA ENRICHMENT (SAFE)
    # --------------------------------------------------
    casa = {}
    us = {}
    acft = {}
    nz = {}
    ca = {}
    manual = {}

    reg = (aircraft.get("Registration") or "").strip().upper()

    if reg.startswith("VH-"):
        casa_row = db.session.execute(
            text("""
                SELECT *
                FROM australia
                WHERE UPPER(TRIM(registration)) = :reg
                LIMIT 1
            """),
            {"reg": reg},
        ).fetchone()

        if casa_row:
            casa = dict(casa_row._mapping)

            # Fill blanks only (do NOT overwrite existing data)
            if not aircraft.get("MSN"):
                aircraft["MSN"] = casa.get("msn")

            if not aircraft.get("Aircraft_Type"):
                aircraft["Aircraft_Type"] = casa.get("aircraftmodel")

            if not aircraft.get("Manufacture_Year"):
                aircraft["Manufacture_Year"] = casa.get("yearmanu")

            if not aircraft.get("Engine_Type"):
                aircraft["Engine_Type"] = casa.get("enginetype")

    elif reg.startswith("N") and "-" not in reg:
        us_row = db.session.execute(
            text("""
                SELECT *
                FROM united_states
                WHERE UPPER(TRIM(registration)) = :reg
                LIMIT 1
            """),
            {"reg": reg},
        ).fetchone()

        if us_row:
            us = dict(us_row._mapping)

            acft = {}

            # Display-friendly reg (already stored with N prefix)
            us["display_reg"] = us.get("registration", reg)

            if not aircraft.get("MSN"):
                aircraft["MSN"] = us.get("msn")

            if not aircraft.get("Manufacture_Year"):
                try:
                    aircraft["Manufacture_Year"] = int(us.get("yearmanu") or 0)
                except:
                    pass

            if not aircraft.get("Engine_Type"):
                aircraft["Engine_Type"] = us.get("enginetype")

    # --------------------------------------------------
    # NEW ZEALAND ENRICHMENT (SAFE)
    # --------------------------------------------------
    nz = {}

    if reg.startswith("ZK-"):
        nz_row = db.session.execute(
            text("""
                SELECT *
                FROM new_zealand
                WHERE UPPER(TRIM(registration)) = :reg
                LIMIT 1
            """),
            {"reg": reg},
        ).fetchone()

        if nz_row:
            nz = dict(nz_row._mapping)

            if not aircraft.get("MSN"):
                aircraft["MSN"] = nz.get("serial")

            if not aircraft.get("Aircraft_Type"):
                aircraft["Aircraft_Type"] = nz.get("model")

            if not aircraft.get("ICAO_Address"):
                aircraft["ICAO_Address"] = nz.get("icao_address")

    # --------------------------------------------------
    # CANADA ENRICHMENT (SAFE)
    # --------------------------------------------------
    ca = {}

    if reg.startswith("C-"):
        ca_row = db.session.execute(
            text("""
                SELECT *
                FROM canada
                WHERE UPPER(TRIM(registration)) = :reg
                LIMIT 1
            """),
            {"reg": reg},
        ).fetchone()

        if ca_row:
            ca = dict(ca_row._mapping)

            if not aircraft.get("MSN"):
                aircraft["MSN"] = ca.get("msn")

            if not aircraft.get("Aircraft_Type"):
                aircraft["Aircraft_Type"] = ca.get("aircraftmodel")

            if not aircraft.get("Manufacture_Year"):
                aircraft["Manufacture_Year"] = ca.get("yearmanu")

            if not aircraft.get("Engine_Type"):
                aircraft["Engine_Type"] = ca.get("enginetype")

    # --------------------------------------------------
    # MANUAL REGISTRY ENRICHMENT (SAFE)
    # --------------------------------------------------
    manual = {}

    try:
        manual_row = db.session.execute(
            text("""
                SELECT *
                FROM aircraft_manual_registry
                WHERE registration = :reg
                LIMIT 1
            """),
            {"reg": reg},
        ).fetchone()

        if manual_row:
            manual = dict(manual_row._mapping)

            if not aircraft.get("MSN"):
                aircraft["MSN"] = manual.get("serial_number")

            if not aircraft.get("Manufacture_Year"):
                aircraft["Manufacture_Year"] = manual.get("year")

            if not aircraft.get("Engine_Type"):
                aircraft["Engine_Type"] = manual.get("engine")
    except Exception:
        pass  # Table may not exist on older installs — enrichment is optional

    # Times seen
    times_seen = db.session.execute(
        text("SELECT COUNT(*) FROM flights WHERE AircraftID = :id"),
        {"id": aircraft_id},
    ).scalar() or 0
    aircraft["Times_Seen"] = times_seen

    # Last sighted
    last_flight_ts = db.session.execute(
        text("SELECT MAX(Timestamp) FROM flights WHERE AircraftID = :id"),
        {"id": aircraft_id},
    ).scalar()

    aircraft["Last_Sighted_Display"] = format_display_dt(last_flight_ts)

    # Latest flight
    latest_flight = db.session.execute(
        text(
            """
            SELECT FlightNumber, Departure, Arrival
            FROM flights
            WHERE AircraftID = :id
            ORDER BY Timestamp DESC
            LIMIT 1
            """
        ),
        {"id": aircraft_id},
    ).fetchone()

    if latest_flight:
        aircraft["FlightNumber"] = latest_flight[0] or aircraft.get("FlightNumber")
        aircraft["Departure"]    = latest_flight[1] or aircraft.get("Departure")
        aircraft["Arrival"]      = latest_flight[2] or aircraft.get("Arrival")

    aircraft["Country_Flag"] = get_country_flag(aircraft.get("Country_of_Reg"))

    # Age calculation
    try:
        yr = aircraft.get("Manufacture_Year")
        m_raw = aircraft.get("Manufacture_Month")

        if yr:
            if m_raw and str(m_raw).isdigit() and 1 <= int(m_raw) <= 12:
                month = int(m_raw)
            else:
                month = 1

            mfg = datetime(yr, month, 1)
            today = datetime.today()
            aircraft["Aircraft_Age"] = (
                today.year
                - mfg.year
                - ((today.month, today.day) < (mfg.month, mfg.day))
            )
        else:
            aircraft["Aircraft_Age"] = "Unknown"
    except Exception:
        logger.exception("Error computing manufacture data")
        aircraft["Aircraft_Age"] = "Unknown"

    # Manufacture month display name
    try:
        m = int(aircraft.get("Manufacture_Month") or 0)
        aircraft["Manufacture_Month_Display"] = MONTH_NAMES[m] if 1 <= m <= 12 else ""
    except (ValueError, TypeError, IndexError):
        aircraft["Manufacture_Month_Display"] = ""

    # Time formatting
    for fld in ("First_Sighted", "Aircraft_Updated"):
        aircraft[f"{fld}_Display"] = format_display_dt(aircraft.get(fld))

    # ---------------------------------------------------------------------------
    # Build image list for carousel
    # Image 1 comes from aircraft.Aircraft_Image
    # Images 2-5 come from aircraft_images table
    # ---------------------------------------------------------------------------
    carousel_images = []

    if aircraft.get("Aircraft_Image"):
        carousel_images.append({
            "filename": aircraft["Aircraft_Image"],
            "url": url_for("static", filename=os.path.join(UPLOAD_SUBFOLDER, aircraft["Aircraft_Image"])),
            "image_number": 1,
            "image_id": None,   # Primary image — deleted via existing delete_image route
        })

    try:
        extra_rows = db.session.execute(
            text(
                """
                SELECT ImageID, Filename, Image_Number
                FROM aircraft_images
                WHERE AircraftID = :id
                ORDER BY Image_Number ASC
                """
            ),
            {"id": aircraft_id},
        ).fetchall()

        for r in extra_rows:
            carousel_images.append({
                "filename": r[1],
                "url": url_for("static", filename=os.path.join(UPLOAD_SUBFOLDER, r[1])),
                "image_number": r[2],
                "image_id": r[0],
            })
    except Exception:
        logger.warning("aircraft_images table not yet available")

    aircraft["carousel_images"] = carousel_images
    aircraft["image_count"] = len(carousel_images)
    aircraft["can_add_image"] = len(carousel_images) < MAX_IMAGES_PER_AIRCRAFT

    # Ownership history
    try:
        ownership_rows = db.session.execute(
            text(
                """
                SELECT ao.OwnerID, ao.From_Date, ao.To_Date, ao.Notes,
                       COALESCE(al.AirlineName, ao.airline_name_snapshot, 'Unknown') AS AirlineName
                FROM aircraft_owners ao
                LEFT JOIN airlines al ON ao.AirlineID = al.AirlineID
                WHERE ao.AircraftID = :id
                ORDER BY ao.From_Date ASC
                """
            ),
            {"id": aircraft_id},
        ).fetchall()
        ownership_history = [dict(r._mapping) for r in ownership_rows]
    except Exception:
        logger.warning("aircraft_owners table not yet available")
        ownership_history = []

    # Flight history
    hist = db.session.execute(
        text(
            """
            SELECT FlightID, FlightNumber, Departure, Arrival, Timestamp, Spotted_At
            FROM flights
            WHERE Registration = :reg
            ORDER BY Timestamp DESC
            """
        ),
        {"reg": aircraft.get("Registration")},
    ).fetchall()

    history = []
    for rec in hist:
        d = dict(rec._mapping)
        d["Timestamp_Display"] = format_display_dt(d.get("Timestamp"))
        d["Spotted_At"] = d.get("Spotted_At") or "Unknown"
        history.append(d)

    total_pages = max(1, ceil(len(history) / per_page))
    start_idx = (page - 1) * per_page
    paged = history[start_idx: start_idx + per_page]

    return render_template(
        "aircraft_info.html",
        aircraft=aircraft,
        casa=casa,
        us=us,
        acft=acft,
        nz=nz,
        ca=ca,
        manual=manual,
        ownership_history=ownership_history,
        flight_history=paged,
        current_page=page,
        total_pages=total_pages,
        current_year=datetime.now().year,
        selected_theme=get_current_theme(),
        cache_bust=int(datetime.utcnow().timestamp()),
        image_import_folder=(
            load_settings().get("aircraft_image_import_folder")
            or (str(Path(os.getenv("AIRTRACK_HOME")) / "pics") if os.getenv("AIRTRACK_HOME") else "/app/static/uploads/aircraft_imports")
        ),
    )


# ---------------------------------------------------------------------------
# Transfer Ownership – /aircraft/transfer_ownership/<id>
# ---------------------------------------------------------------------------
@aircraft_bp.route("/transfer_ownership/<int:aircraft_id>", methods=["GET", "POST"], endpoint="transfer_ownership")

def transfer_ownership(aircraft_id: int):
    row = db.session.execute(
        text(
            """
            SELECT ac.AircraftID, ac.Registration, ac.Aircraft_Type,
                   ac.AirlineID, al.AirlineName
            FROM aircraft ac
            LEFT JOIN airlines al ON ac.AirlineID = al.AirlineID
            WHERE ac.AircraftID = :id
            """
        ),
        {"id": aircraft_id},
    ).fetchone()

    if not row:
        flash("Aircraft not found.", "danger")
        return redirect(url_for("aircraft.aircraft_table"))

    aircraft = dict(row._mapping)

    # Fetch current open operator from history (more reliable than aircraft.AirlineID)
    open_row = db.session.execute(
        text(
            """
            SELECT ao.AirlineID, ao.airline_name_snapshot, ao.From_Date
            FROM aircraft_owners ao
            WHERE ao.AircraftID = :id AND ao.To_Date IS NULL
            ORDER BY ao.From_Date DESC
            LIMIT 1
            """
        ),
        {"id": aircraft_id},
    ).fetchone()
    current_operator = dict(open_row._mapping) if open_row else None

    airline_rows = db.session.execute(
        text("SELECT AirlineID, AirlineName FROM airlines WHERE Ceased_Operations = 0 ORDER BY AirlineName")
    ).fetchall()
    airlines = [dict(r._mapping) for r in airline_rows]

    if request.method == "POST":
        new_airline_id = request.form.get("new_airline_id") or None
        transfer_date  = request.form.get("transfer_date")
        entity_name    = request.form.get("entity_name", "").strip() or None
        notes          = request.form.get("notes", "").strip() or None

        if not transfer_date:
            flash("Transfer date is required.", "danger")
            return render_template(
                "transfer_ownership.html",
                aircraft=aircraft,
                current_operator=current_operator,
                airlines=airlines,
                selected_theme=get_current_theme(),
            )

        # Duplicate guard — same airline (or both non-airline) already open
        if current_operator:
            same_airline = (
                new_airline_id is not None
                and current_operator["AirlineID"] is not None
                and int(new_airline_id) == int(current_operator["AirlineID"])
            )
            both_non_airline = (
                new_airline_id is None
                and current_operator["AirlineID"] is None
            )
            if same_airline or both_non_airline:
                flash("That operator is already recorded as the current operator for this aircraft.", "warning")
                return render_template(
                    "transfer_ownership.html",
                    aircraft=aircraft,
                    current_operator=current_operator,
                    airlines=airlines,
                    selected_theme=get_current_theme(),
                )

        try:
            # Close current operator record
            db.session.execute(
                text(
                    "UPDATE aircraft_owners "
                    "SET To_Date = :transfer_date "
                    "WHERE AircraftID = :aircraft_id AND To_Date IS NULL"
                ),
                {"transfer_date": transfer_date, "aircraft_id": aircraft_id},
            )

            # Determine snapshot name — airline name if linked, entity_name if not
            if new_airline_id:
                snap = db.session.execute(
                    text("SELECT AirlineName FROM airlines WHERE AirlineID = :id"),
                    {"id": new_airline_id},
                ).scalar()
            else:
                snap = entity_name  # e.g. "Phoenix Aviation Capital"

            # Build combined notes
            combined_notes = notes
            if entity_name and new_airline_id:
                combined_notes = f"{entity_name} — {notes}" if notes else entity_name
            elif entity_name and not new_airline_id:
                combined_notes = f"{entity_name} — {notes}" if notes else entity_name

            # Open new operator record (airline_id may be NULL for non-airline entities)
            db.session.execute(
                text(
                    "INSERT INTO aircraft_owners "
                    "(AircraftID, AirlineID, airline_name_snapshot, From_Date, To_Date, Notes) "
                    "VALUES (:aircraft_id, :airline_id, :snap, :from_date, NULL, :notes)"
                ),
                {
                    "aircraft_id": aircraft_id,
                    "airline_id":  new_airline_id,
                    "snap":        snap,
                    "from_date":   transfer_date,
                    "notes":       combined_notes,
                },
            )

            # Update aircraft current operator
            db.session.execute(
                text("UPDATE aircraft SET AirlineID = :airline_id WHERE AircraftID = :aircraft_id"),
                {"airline_id": new_airline_id, "aircraft_id": aircraft_id},
            )

            db.session.commit()
            flash("Operator transfer recorded successfully.", "success")
            return redirect(url_for("aircraft.aircraft_info", aircraft_id=aircraft_id))

        except Exception as e:
            db.session.rollback()
            logger.exception("❌ Failed to record ownership transfer")
            flash(f"Failed to record transfer: {e}", "danger")

    return render_template(
        "transfer_ownership.html",
        aircraft=aircraft,
        current_operator=current_operator,
        airlines=airlines,
        selected_theme=get_current_theme(),
    )


# ---------------------------------------------------------------------------
# Edit Aircraft – /aircraft/edit/<id>
# ---------------------------------------------------------------------------
@aircraft_bp.route("/edit/<int:aircraft_id>", methods=["GET", "POST"], endpoint="edit_aircraft")

def edit_aircraft(aircraft_id: int):
    row = db.session.execute(
        text(
            """
            SELECT AircraftID, Registration, FlightNumber, Aircraft_Type, MSN,
                AirlineID, Spotted_At, Category, Country_of_Reg, Times_Seen,
                Sightings, Manufacture_Year, Manufacture_Month, ICAO_Address,
                Departure, Arrival, Notes
            FROM aircraft
            WHERE AircraftID = :id
            """
        ),
        {"id": aircraft_id},
    ).mappings().fetchone()

    if not row:
        flash("Aircraft not found.", "danger")
        return redirect(url_for("aircraft.aircraft_table"))

    aircraft = dict(row)  # row is already a RowMapping (.mappings()); it has no ._mapping

    airline_rows = db.session.execute(
        text("SELECT AirlineID, AirlineName FROM airlines ORDER BY AirlineName")
    ).fetchall()
    airlines = [dict(r._mapping) for r in airline_rows]
    logger.info("✅ Airlines loaded for edit form: %s", airlines)

    if request.method == "POST":
        form = request.form
        save_mode = form.get("save_mode", "edit")

        registration    = (form.get("Registration") or "").strip().upper()
        flight_number   = (form.get("FlightNumber") or "").strip().upper()
        aircraft_type   = form.get("Aircraft_Type") or ""
        msn             = form.get("MSN") or ""
        spotted_at      = form.get("Spotted_At") or ""
        category        = form.get("Category") or ""
        country_of_reg  = form.get("Country_of_Reg") or ""
        notes           = form.get("Notes") or ""

        airline_id_raw = form.get("AirlineID") or ""
        airline_id = int(airline_id_raw) if airline_id_raw.isdigit() else None

        manufacture_year_raw = form.get("Manufacture_Year") or ""
        manufacture_year = (
            int(manufacture_year_raw)
            if manufacture_year_raw.isdigit() and 1900 <= int(manufacture_year_raw) <= 2100
            else None
        )

        manufacture_month_raw = form.get("Manufacture_Month") or "0"
        manufacture_month = (
            None
            if manufacture_month_raw in ("", "0")
            else int(manufacture_month_raw)
            if manufacture_month_raw.isdigit()
            else None
        )

        icao_address = (form.get("ICAO_Address") or "").strip()
        departure    = (form.get("Departure") or "").strip().upper()
        arrival      = (form.get("Arrival") or "").strip().upper()
        now_utc      = datetime.utcnow()

        try:
            if save_mode == "new":
                # Airline succession (7838): see edit_aircraft_routes.py; same behaviour for this new-flight path.
                if airline_id is not None and airline_id == aircraft.get("AirlineID"):
                    airline_id = apply_operator_succession(db.session, aircraft_id, airline_id, now_utc)
                else:
                    airline_id = resolve_airline_id(airline_id, now_utc)

            db.session.execute(
                text(
                    """
                    UPDATE aircraft SET
                        AirlineID        = :AirlineID,
                        Registration     = :Registration,
                        FlightNumber     = :FlightNumber,
                        Aircraft_Type    = :Aircraft_Type,
                        MSN              = :MSN,
                        Category         = :Category,
                        Country_of_Reg   = :Country_of_Reg,
                        Manufacture_Year = :Manufacture_Year,
                        Manufacture_Month= :Manufacture_Month,
                        ICAO_Address     = :ICAO_Address,
                        Spotted_At       = :Spotted_At,
                        Notes            = :Notes,
                        Departure        = :Departure,
                        Arrival          = :Arrival,
                        Aircraft_Updated = :Aircraft_Updated
                    WHERE AircraftID     = :AircraftID
                    """
                ),
                {
                    "AirlineID": airline_id,
                    "Registration": registration,
                    "FlightNumber": flight_number,
                    "Aircraft_Type": aircraft_type,
                    "MSN": msn,
                    "Category": category,
                    "Country_of_Reg": country_of_reg,
                    "Manufacture_Year": manufacture_year,
                    "Manufacture_Month": manufacture_month,
                    "ICAO_Address": icao_address,
                    "Spotted_At": spotted_at,
                    "Notes": notes,
                    "Departure": departure,
                    "Arrival": arrival,
                    "Aircraft_Updated": now_utc,
                    "AircraftID": aircraft_id,
                },
            )

            if save_mode == "new":
                db.session.execute(
                    text(
                        """
                        INSERT INTO flights (
                            AircraftID, AirlineID, FlightNumber, Registration, MSN,
                            Aircraft_Type, Departure, Arrival,
                            Country_of_Reg, Timestamp, Spotted_At
                        ) VALUES (
                            :AircraftID, :AirlineID, :FlightNumber, :Registration, :MSN,
                            :Aircraft_Type, :Departure, :Arrival,
                            :Country_of_Reg, :Timestamp, :Spotted_At
                        )
                        """
                    ),
                    {
                        "AircraftID": aircraft_id,
                        "AirlineID": airline_id,
                        "FlightNumber": flight_number,
                        "Registration": registration,
                        "MSN": msn,
                        "Aircraft_Type": aircraft_type,
                        "Departure": departure,
                        "Arrival": arrival,
                        "Country_of_Reg": country_of_reg,
                        "Timestamp": now_utc,
                        "Spotted_At": spotted_at,
                    },
                )

                db.session.execute(
                    text(
                        "UPDATE aircraft SET Aircraft_Updated = :ts, FlightNumber = :fn "
                        "WHERE AircraftID = :id"
                    ),
                    {"ts": now_utc, "id": aircraft_id, "fn": flight_number},
                )

            db.session.commit()

            from utils.aircraft_photo_metadata import identity, stamp_jpeg
            new_identity = identity(registration, msn, icao_address)
            old_identity = identity(aircraft.get('Registration'), aircraft.get('MSN'), aircraft.get('ICAO_Address'))
            if new_identity != old_identity:
                try:
                    photo_rows = db.session.execute(text("SELECT Aircraft_Image FROM aircraft WHERE AircraftID=:id UNION SELECT Filename FROM aircraft_images WHERE AircraftID=:id"), {'id': aircraft_id}).fetchall()
                    for photo_row in photo_rows:
                        name = photo_row[0]
                        if name and os.path.basename(name) == name:
                            photo_path = os.path.join(str(current_app.static_folder), UPLOAD_SUBFOLDER, name)
                            if os.path.isfile(photo_path):
                                stamp_jpeg(photo_path, new_identity)
                except Exception:
                    logger.exception("Aircraft saved but linked photo metadata refresh failed")
                    flash("Aircraft saved; some photo metadata could not be refreshed.", "warning")

            flash(
                "Aircraft updated and new flight logged." if save_mode == "new"
                else "Aircraft updated successfully.",
                "success",
            )
            return redirect(url_for("aircraft.aircraft_info", aircraft_id=aircraft_id))

        except Exception as e:
            db.session.rollback()
            logger.exception("❌ Failed to update aircraft")
            flash(f"Failed to update aircraft: {e}", "danger")

    return render_template(
        "edit_aircraft.html",
        aircraft=aircraft,
        airlines=airlines,
        selected_theme=get_current_theme(),
        cache_bust=int(datetime.utcnow().timestamp()),
    )


# ---------------------------------------------------------------------------
# Upload aircraft image – /aircraft/upload
# Supports primary image (image 1) and additional images (2–5).
# Naming convention: REG-N.jpg  e.g. VH-OXY-1.jpg, VH-OXY-2.jpg
# ---------------------------------------------------------------------------
@aircraft_bp.route("/upload", methods=["GET", "POST"])

def upload_aircraft_image():
    if request.method == "POST":
        airline_id   = request.form.get("airline")
        registration = request.form.get("registration", "").strip().upper()
        image        = request.files.get("image")

        if not all([airline_id, registration, image]):
            flash("Airline, registration, and image are all required.", "danger")
            return redirect(url_for("aircraft.upload_aircraft_image"))

        # Look up the AircraftID
        ac_row = db.session.execute(
            text("SELECT AircraftID, Aircraft_Image, Registration, MSN, ICAO_Address FROM aircraft WHERE UPPER(TRIM(Registration)) = :reg"),
            {"reg": registration},
        ).fetchone()

        if not ac_row:
            flash(f"Aircraft {registration} not found in database.", "danger")
            return redirect(url_for("aircraft.upload_aircraft_image"))

        aircraft_id   = ac_row[0]
        primary_image = ac_row[1]

        # Count existing images
        extra_count = db.session.execute(
            text("SELECT COUNT(*) FROM aircraft_images WHERE AircraftID = :id"),
            {"id": aircraft_id},
        ).scalar() or 0

        total_images = (1 if primary_image else 0) + extra_count

        if total_images >= MAX_IMAGES_PER_AIRCRAFT:
            flash(f"Maximum of {MAX_IMAGES_PER_AIRCRAFT} images allowed per aircraft.", "danger")
            return redirect(url_for("aircraft.upload_aircraft_image"))

        # Determine next image number
        next_number = total_images + 1

        # Build filename: REG-N.jpg (always .jpg regardless of source extension)
        safe_reg  = secure_filename(registration)
        filename  = f"{safe_reg}-{next_number}.jpg"

        upload_dir = os.path.join(str(current_app.static_folder), UPLOAD_SUBFOLDER)
        os.makedirs(upload_dir, exist_ok=True)
        filepath = os.path.join(upload_dir, filename)

        try:
            from utils.aircraft_photo_metadata import identity, save_photo
            save_photo(image.stream, filepath, identity(ac_row[2], ac_row[3], ac_row[4]))

            if next_number == 1:
                # Save as primary image
                with db.engine.begin() as conn:
                    conn.execute(
                        text("UPDATE aircraft SET Aircraft_Image = :fn WHERE AircraftID = :id"),
                        {"fn": filename, "id": aircraft_id},
                    )
            else:
                # Save as additional image
                with db.engine.begin() as conn:
                    conn.execute(
                        text(
                            """
                            INSERT INTO aircraft_images (AircraftID, Registration, Filename, Image_Number)
                            VALUES (:id, :reg, :fn, :num)
                            """
                        ),
                        {"id": aircraft_id, "reg": registration, "fn": filename, "num": next_number},
                    )

            flash(f"Image {next_number} uploaded successfully!", "success")
            from routes.community_photos import maybe_share_upload
            maybe_share_upload(aircraft_id, filename)

        except Exception:
            logger.exception("❌ Failed image upload")
            flash("Failed to upload image or update database.", "danger")

        return redirect(url_for("aircraft.aircraft_info", aircraft_id=aircraft_id))

    # GET — load airlines
    try:
        airlines = [
            dict(r._mapping)
            for r in db.session.execute(
                text("SELECT AirlineID, AirlineName FROM airlines ORDER BY AirlineName")
            ).fetchall()
        ]
    except Exception:
        logger.exception("❌ Airline list load error")
        airlines = []

    prefill_registration = request.args.get("registration", "").strip().upper()
    prefill_airline_id = None

    if prefill_registration:
        ac_row = db.session.execute(
            text("SELECT AirlineID FROM aircraft WHERE UPPER(TRIM(Registration)) = :reg"),
            {"reg": prefill_registration},
        ).fetchone()
        if ac_row:
            prefill_airline_id = ac_row[0]

    return render_template(
        "upload_aircraft_image.html",
        airlines=airlines,
        prefill_registration=prefill_registration,
        prefill_airline_id=prefill_airline_id,
        selected_theme=get_current_theme(),
        cache_bust=int(datetime.utcnow().timestamp()),
    )


# ---------------------------------------------------------------------------
# Delete primary image – /aircraft/delete_image/<id>
# ---------------------------------------------------------------------------
@aircraft_bp.route("/delete_image/<int:aircraft_id>", methods=["POST"])

def delete_image(aircraft_id):
    """Remove primary aircraft image file and clear DB reference."""
    try:
        with db.engine.begin() as conn:
            fn_row = conn.execute(
                text("SELECT Aircraft_Image FROM aircraft WHERE AircraftID = :id"),
                {"id": aircraft_id},
            ).fetchone()

            if fn_row and fn_row[0]:
                filename = str(fn_row[0])
                path = os.path.join(
                    str(current_app.static_folder), UPLOAD_SUBFOLDER, filename
                )

                if os.path.exists(path):
                    os.remove(path)

                conn.execute(
                    text("UPDATE aircraft SET Aircraft_Image = NULL WHERE AircraftID = :id"),
                    {"id": aircraft_id},
                )

        flash("Image deleted successfully.", "success")

    except Exception:
        logger.exception("❌ Failed to delete image")
        flash("Could not delete image.", "danger")

    return redirect(url_for("aircraft.aircraft_info", aircraft_id=aircraft_id))


# ---------------------------------------------------------------------------
# Delete extra image – /aircraft/delete_extra_image/<image_id>
# ---------------------------------------------------------------------------
@aircraft_bp.route("/delete_extra_image/<int:image_id>", methods=["POST"])

def delete_extra_image(image_id):
    """Remove an additional aircraft image (images 2-5) from disk and DB."""
    try:
        with db.engine.begin() as conn:
            row = conn.execute(
                text("SELECT AircraftID, Filename FROM aircraft_images WHERE ImageID = :id"),
                {"id": image_id},
            ).fetchone()

            if not row:
                flash("Image not found.", "danger")
                return redirect(url_for("aircraft.aircraft_table"))

            aircraft_id = row[0]
            filename    = row[1]

            path = os.path.join(str(current_app.static_folder), UPLOAD_SUBFOLDER, filename)
            if os.path.exists(path):
                os.remove(path)

            conn.execute(
                text("DELETE FROM aircraft_images WHERE ImageID = :id"),
                {"id": image_id},
            )

        flash("Image deleted successfully.", "success")

    except Exception:
        logger.exception("❌ Failed to delete extra image")
        flash("Could not delete image.", "danger")

    return redirect(url_for("aircraft.aircraft_info", aircraft_id=aircraft_id))

# ---------------------------------------------------------------------------
# Quick Add Image – /aircraft/quick_add_image/<aircraft_id>
# ---------------------------------------------------------------------------
@aircraft_bp.route("/quick_add_image/<int:aircraft_id>", methods=["GET", "POST"])

def quick_add_image(aircraft_id):
    _airtrack_home = os.getenv("AIRTRACK_HOME", "")
    PICS_DIR = (
        Path(os.getenv("AIRTRACK_PICS_DIR"))
        if os.getenv("AIRTRACK_PICS_DIR")
        else (Path(_airtrack_home) / "pics" if _airtrack_home else Path("/home/airtrack/pics"))
    )

    try:
        ac_row = db.session.execute(
            text("SELECT Registration, Aircraft_Image FROM aircraft WHERE AircraftID = :id"),
            {"id": aircraft_id},
        ).fetchone()

        if not ac_row:
            flash("Aircraft not found.", "danger")
            return redirect(url_for("aircraft.aircraft_info", aircraft_id=aircraft_id))

        registration = str(ac_row[0]).strip().upper()
        primary_image = ac_row[1]

        extra_count = db.session.execute(
            text("SELECT COUNT(*) FROM aircraft_images WHERE AircraftID = :id"),
            {"id": aircraft_id},
        ).scalar() or 0

        total_images = (1 if primary_image else 0) + extra_count

        if total_images >= MAX_IMAGES_PER_AIRCRAFT:
            flash(f"Maximum of {MAX_IMAGES_PER_AIRCRAFT} images already reached for {registration}.", "danger")
            return redirect(url_for("aircraft.aircraft_info", aircraft_id=aircraft_id))

        found_path = None
        for ext in (".jpg", ".jpeg", ".png"):
            candidate = PICS_DIR / f"{registration}{ext}"
            if candidate.exists():
                found_path = candidate
                break

        if not found_path:
            flash(f"No image found in pics folder for {registration}. Drop {registration}.jpg there first.", "warning")
            return redirect(url_for("aircraft.aircraft_info", aircraft_id=aircraft_id))

        next_number = total_images + 1
        safe_reg = secure_filename(registration)
        filename = f"{safe_reg}-{next_number}.jpg"

        upload_dir = Path(str(current_app.static_folder)) / UPLOAD_SUBFOLDER
        upload_dir.mkdir(parents=True, exist_ok=True)
        dest = upload_dir / filename

        shutil.move(str(found_path), str(dest))

        if next_number == 1:
            with db.engine.begin() as conn:
                conn.execute(
                    text("UPDATE aircraft SET Aircraft_Image = :fn WHERE AircraftID = :id"),
                    {"fn": filename, "id": aircraft_id},
                )
        else:
            with db.engine.begin() as conn:
                conn.execute(
                    text(
                        """
                        INSERT INTO aircraft_images (AircraftID, Registration, Filename, Image_Number)
                        VALUES (:id, :reg, :fn, :num)
                        """
                    ),
                    {"id": aircraft_id, "reg": registration, "fn": filename, "num": next_number},
                )

        flash(f"Image {next_number} added for {registration}.", "success")

    except Exception:
        logger.exception("❌ Failed quick add image")
        flash("Failed to add image.", "danger")

    return redirect(url_for("aircraft.aircraft_info", aircraft_id=aircraft_id))
