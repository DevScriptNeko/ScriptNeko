"""Public session gate; CSRF/origin/rate limits still apply before verification."""

import sqlite3
from flask import Blueprint, current_app, request, session, jsonify, make_response
from scriptneko.services.projects import ProjectError
from scriptneko.services.guest_entry import guest_grant_key
from .project_session import project_session

guest_entry_bp = Blueprint("guest_entry_v1", __name__, url_prefix="/api/v1/projects")


@guest_entry_bp.post("/<project_id>/guest-session")
@project_session("guest_entry")
def unlock(service, actor, project_id):
    if request.args:
        raise ProjectError("invalid", "Query parameters are not supported")
    body = request.get_json(silent=True)
    if isinstance(body, dict) and "token" in body and not current_app.extensions['scriptneko'].secure_capability_transport():
        return make_response(jsonify(success=False, code="secure_transport_required", error="HTTPS required for guest links"), 403)
    # The security adapter resolves proxy policy; plugin receives the same IP as login.
    try:
        grant = service.unlock(
            project_id, body, request.remote_addr or "UNKNOWN"
        )
    except sqlite3.Error as error:
        raise ProjectError(
            "unavailable", "Guest access database unavailable"
        ) from error
    session[guest_grant_key(grant.project_id)] = grant.stamp
    return {"success": True, "project_id": grant.project_id}
