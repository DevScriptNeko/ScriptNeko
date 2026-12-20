"""Project feature administration through the current browser session."""

from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

project_features_bp = Blueprint(
    "project_features_v1", __name__, url_prefix="/api/v1/projects"
)


@project_features_bp.route("/<project_id>/features", methods=["GET", "PATCH"])
@project_session("project_features")
def features(service, actor, project_id):
    if request.args:
        raise EditError("invalid", "Unsupported query")
    if request.method == "GET":
        return service.read(actor, project_id)
    return service.update(actor, project_id, request.get_json(silent=True))
