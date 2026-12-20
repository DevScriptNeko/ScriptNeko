"""Bearer-only hook discovery and translation over Local Device API 2."""
from flask import Blueprint, current_app, jsonify, request
from scriptneko.services.edits import EditError
from .local_device import authorize, device_endpoint, query

hook_lookup_bp = Blueprint('hook_lookup_v1', __name__, url_prefix='/api/v1/local-device')


@hook_lookup_bp.get('/projects/<project_id>/hook/handshake')
@device_endpoint
def handshake(project_id):
    query()
    project, user = authorize(project_id, scope='hook')
    return jsonify(success=True, api_version=2, server_id=current_app.extensions['scriptneko'].server_id,
                   project_id=project.id, actor_id=user['id'])


@hook_lookup_bp.post('/projects/<project_id>/hook/translate')
@device_endpoint
def translate(project_id):
    project, _ = authorize(project_id, scope='hook')
    query()
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {'text'}:
        raise EditError('invalid', 'Expected JSON with text only')
    return jsonify(current_app.extensions['scriptneko'].hook_lookup.translate(project.id, data['text']))
