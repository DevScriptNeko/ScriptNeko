"""Browser session boundary for local OS window control."""
from flask import Blueprint, request
from .project_session import project_session
from .device_connections import local_request

overlay_windows_bp = Blueprint('overlay_windows_v1', __name__, url_prefix='/api/v1/projects')


@overlay_windows_bp.post('/<project_id>/local-overlay-windows')
@project_session('overlay_windows')
def register(service, actor, project_id):
    local_request()
    return service.register(actor, project_id, request.get_json(silent=True))


@overlay_windows_bp.post('/<project_id>/local-overlay-windows/<window_id>')
@project_session('overlay_windows')
def command(service, actor, project_id, window_id):
    local_request()
    return service.command(actor, project_id, window_id, request.get_json(silent=True))
