"""Versioned project information for authorized browser members and guests."""

from flask import Blueprint, request
from .project_session import project_session

project_info_bp = Blueprint("project_info_v1", __name__, url_prefix="/api/v1/projects")


@project_info_bp.route("/<project_id>/info", methods=["GET", "PATCH"])
@project_session("project_info")
def info(service, actor, project_id):
    if request.method == "GET":
        return service.read(actor, project_id)
    return service.update(actor, project_id, request.get_json(silent=True))
