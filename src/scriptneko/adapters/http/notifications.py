"""Account-scoped notification API; actor is always derived from the session."""

import sqlite3
from flask import Blueprint, current_app, request, session
from scriptneko.services.projects import ProjectError
from .projects import authenticated

notifications_bp = Blueprint(
    "notifications_v1", __name__, url_prefix="/api/v1/notifications"
)


def handle(method, *args):
    if request.args and method != "read":
        raise ProjectError("invalid", "Query parameters are not supported")
    try:
        return getattr(current_app.extensions["scriptneko"].notifications, method)(
            session.get("user_id"), *args
        )
    except sqlite3.Error as error:
        raise ProjectError(
            "unavailable", "Notifications database unavailable"
        ) from error


@notifications_bp.get("")
@authenticated
def read():
    if set(request.args) - {"cursor"} or any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise ProjectError("invalid", "Only one notification cursor is supported")
    try:
        return current_app.extensions["scriptneko"].notifications.read(
            session.get("user_id"), cursor=request.args.get("cursor"))
    except sqlite3.Error as error:
        raise ProjectError("unavailable", "Notifications database unavailable") from error


@notifications_bp.put("/<int:notification_id>/read-state")
@authenticated
def mark(notification_id):
    return handle("mark", notification_id, request.get_json(silent=True))


@notifications_bp.put("/read-state")
@authenticated
def mark_all():
    return handle("mark_all", request.get_json(silent=True))
