"""Session adapters; editor guests and review members retain separate policies."""

from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

glossary_bp = Blueprint("glossary_v1", __name__, url_prefix="/api/v1/projects")


def handle(service, actor, project_id, surface):
    if request.args:
        raise EditError("invalid", "Unsupported glossary query")
    if request.method == "GET":
        return service.read(actor, project_id, surface=surface)
    return service.replace(
        actor, project_id, request.get_json(silent=True), surface=surface
    )


@glossary_bp.route("/<project_id>/glossary", methods=["GET", "PUT"])
@project_session("glossary")
def editor(service, actor, project_id):
    return handle(service, actor, project_id, "editor")


@glossary_bp.route("/<project_id>/review/glossary", methods=["GET", "PUT"])
@project_session("glossary")
def review(service, actor, project_id):
    return handle(service, actor, project_id, "review")
