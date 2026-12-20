"""Versioned browser file group API; authority is owned by the use case."""
from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

file_groups_bp = Blueprint("file_groups_v1", __name__, url_prefix="/api/v1/projects")


@file_groups_bp.route("/<project_id>/file-groups", methods=["GET", "POST"])
@file_groups_bp.route("/<project_id>/file-groups/<int:group_id>", methods=["PUT", "DELETE"])
@project_session("file_groups")
def file_groups(service, actor, project_id, group_id=None):
    if request.args:
        raise EditError("invalid", "Unsupported query")
    if request.method == "GET":
        return service.read(actor, project_id)
    action = {"POST": "create", "PUT": "update", "DELETE": "delete"}[request.method]
    return service.mutate(actor, project_id, action, request.get_json(silent=True), group_id)
