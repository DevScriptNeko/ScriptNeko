"""Public/private statistics, using service authorization rather than editor grants."""

from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

statistics_bp = Blueprint("statistics_v1", __name__, url_prefix="/api/v1/projects")


@statistics_bp.route("/<project_id>/statistics/summary", defaults={"view": "summary"})
@statistics_bp.route("/<project_id>/statistics/page", defaults={"view": "page"})
@project_session("statistics")
def statistics(service, actor, project_id, view):
    if request.args:
        raise EditError("invalid", "Unsupported query")
    return service.read(actor, project_id, view)
