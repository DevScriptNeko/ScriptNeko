"""Versioned dashboard read model endpoint."""

import sqlite3
from flask import Blueprint, current_app, jsonify, session
from scriptneko.services.projects import ProjectError


dashboard_bp = Blueprint("dashboard_v1", __name__, url_prefix="/api/v1/dashboard")


def authenticated(function):
    function._access_policy = "authenticated-service"
    return function


@dashboard_bp.get("")
@authenticated
def snapshot():
    try:
        return jsonify(
            current_app.extensions["scriptneko"].dashboard.snapshot(
                session.get("user_id")
            )
        )
    except sqlite3.Error as error:
        raise ProjectError("unavailable", "Dashboard data unavailable") from error
