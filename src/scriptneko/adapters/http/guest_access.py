"""Versioned administrator-only guest and download policy."""

from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

guest_access_bp = Blueprint("guest_access_v1", __name__, url_prefix="/api/v1/projects")


@guest_access_bp.route("/<project_id>/guest-access", methods=["GET", "PATCH"])
@project_session("guest_access")
def policy(service, actor, project_id):
    if request.args:
        raise EditError("invalid", "Unsupported query")
    if request.method == "GET":
        return service.read(actor, project_id)
    return service.update(actor, project_id, request.get_json(silent=True))
