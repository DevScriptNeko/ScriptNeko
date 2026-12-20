"""Native bearer-only write boundary; browser sessions cannot authorize it."""
from flask import Blueprint, current_app, jsonify, request
from scriptneko.services.edits import Actor
from .local_device import authorize, device_endpoint, query

native_edits_bp = Blueprint('native_edits_v1', __name__, url_prefix='/api/v1/local-device/projects')


@native_edits_bp.patch('/<project_id>/documents/<document_id>/entries/<int:entry_id>')
@device_endpoint
def update(project_id, document_id, entry_id):
    _, user = authorize(project_id)
    query()
    return jsonify(current_app.extensions['scriptneko'].edits.update_native(
        Actor(user_id=user['id']), project_id, document_id, entry_id,
        request.get_json(silent=True), ip=request.remote_addr or 'UNKNOWN'))
