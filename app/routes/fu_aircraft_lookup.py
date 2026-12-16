"""Opt-in read-only aircraft lookup for the Field Unit (FU2 only)."""

import hmac
import os
import re

from flask import Blueprint, jsonify, request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from extensions import db


bp = Blueprint("fu_aircraft_lookup", __name__)
_MARK = re.compile(r"(?:[A-Z0-9]{2,16}|[A-Z0-9]{1,10}-[A-Z0-9]{1,10})")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{32,128}")


@bp.get("/api/fu/v1/aircraft")
def aircraft():
    token = os.environ.get("AIRTRACK_FU_LOOKUP_TOKEN", "")
    if not _TOKEN.fullmatch(token):
        return jsonify(error="disabled"), 404
    presented = request.headers.get("Authorization", "").encode("utf-8")
    if not hmac.compare_digest(presented, ("Bearer " + token).encode("ascii")):
        return jsonify(error="unauthorized"), 401

    mark = (request.args.get("registration") or "").strip().upper()
    if not _MARK.fullmatch(mark) or len(mark) > 16:
        return jsonify(error="invalid_registration"), 400

    try:
        rows = db.session.execute(
            text(
                "SELECT Registration, Country_of_Reg FROM aircraft "
                "WHERE Registration = :registration"
            ),
            {"registration": mark},
        )
        countries = {}
        for registration, country in rows:
            # Verify exact text ourselves as DB collation can be permissive.
            if (registration or "").strip().upper() != mark:
                continue
            country = (country or "").strip()
            if country and len(country) <= 100 and country.isprintable():
                countries[country.casefold()] = country
    except SQLAlchemyError:
        return jsonify(error="lookup_unavailable"), 503

    if len(countries) > 1:
        return jsonify(error="ambiguous_registration"), 409
    if not countries:
        return jsonify(error="not_found"), 404
    response = jsonify(registration=mark, country=next(iter(countries.values())))
    response.headers["Cache-Control"] = "no-store"
    return response
