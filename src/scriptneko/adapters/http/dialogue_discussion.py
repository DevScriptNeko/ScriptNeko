"""Browser transport for discussion v1; project authority lives in the service."""

from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

discussion_bp = Blueprint("discussion_v1", __name__, url_prefix="/api/v1/projects")
authorized = project_session("discussion")


@discussion_bp.route(
    "/<project_id>/entries/<int:entry_id>/comments", methods=["GET", "POST"]
)
@authorized
def comments(service, actor, project_id, entry_id):
    if request.method == "GET":
        if any(len(request.args.getlist(key)) != 1 for key in request.args):
            raise EditError("invalid", "Repeated comment query fields")
        return service.comments(actor, project_id, entry_id, query=dict(request.args))
    return service.add(actor, project_id, entry_id, request.get_json(silent=True))


@discussion_bp.get("/<project_id>/entries/<int:entry_id>/history")
@authorized
def history(service, actor, project_id, entry_id):
    return service.history(actor, project_id, entry_id)


@discussion_bp.get("/<project_id>/activity")
@authorized
def activity(service, actor, project_id):
    if set(request.args) - {"limit", "offset"} or any(
        len(request.args.getlist(key)) != 1 for key in request.args
    ):
        raise EditError("invalid", "Unsupported activity query")
    return service.activity(
        actor,
        project_id,
        limit=request.args.get("limit", 30),
        offset=request.args.get("offset", 0),
    )
