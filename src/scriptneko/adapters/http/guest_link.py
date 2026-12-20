"""One canonical guest-link lifecycle, always administrator authorized."""

from flask import Blueprint, current_app, request, jsonify, make_response
from scriptneko.services.edits import EditError
from .project_session import project_session

guest_link_bp = Blueprint("guest_link_v1", __name__, url_prefix="/api/v1/projects")


def no_query():
    if request.args:
        raise EditError("invalid", "Query parameters are not supported")


@guest_link_bp.get("/<project_id>/guest-link")
@project_session("guest_link")
def read(service, actor, project_id):
    no_query()
    return service.read(actor, project_id)


@guest_link_bp.post("/<project_id>/guest-link")
@project_session("guest_link")
def create(service, actor, project_id):
    no_query()
    if not current_app.extensions['scriptneko'].secure_capability_transport():
        return make_response(jsonify(success=False, code="secure_transport_required",
                                     error="HTTPS required for guest links"), 403)
    return service.create(actor, project_id, request.get_json(silent=True))


@guest_link_bp.delete("/<project_id>/guest-link")
@project_session("guest_link")
def revoke(service, actor, project_id):
    no_query()
    return service.revoke(actor, project_id, request.get_json(silent=True))
