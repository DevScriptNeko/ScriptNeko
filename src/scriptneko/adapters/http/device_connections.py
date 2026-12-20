"""Local pairing is a session + CSRF operation, never a bearer-device action."""
from flask import Blueprint, current_app, request
from scriptneko.services.edits import EditError
from .project_session import project_session

device_connections_bp = Blueprint('device_connections_v1', __name__, url_prefix='/api/v1/projects')


def local_request():
    runtime = current_app.extensions['scriptneko']
    if runtime.closing.is_set():
        raise EditError('unavailable', 'Server is stopping')
    if not runtime.direct_loopback():
        raise EditError('sign_in_required', 'Direct local connection required')
    if request.args:
        raise EditError('invalid', 'Unsupported query')


def empty_body():
    if request.get_data() and request.get_json(silent=True) != {}:
        raise EditError('invalid', 'Empty body required')


@device_connections_bp.route('/<project_id>/local-devices/credentials', methods=['POST', 'DELETE'])
@project_session('device_connections')
def credentials(service, actor, project_id):
    local_request()
    if request.method == 'POST':
        return service.pair(actor, project_id, request.get_json(silent=True))
    empty_body()
    return service.revoke(actor, project_id)


@device_connections_bp.post('/<project_id>/local-devices/native-launch')
@project_session('device_connections')
def launch(service, actor, project_id):
    local_request()
    return service.start(actor, project_id, request.get_json(silent=True))


@device_connections_bp.post('/<project_id>/local-devices/native-prepare')
@project_session('device_connections')
def prepare_native(service, actor, project_id):
    local_request()
    return service.start(actor, project_id, request.get_json(silent=True), hidden=True)


@device_connections_bp.post('/<project_id>/local-devices/luna-launch-intent')
@project_session('device_connections')
def luna_launch_intent(service, actor, project_id):
    local_request()
    return service.luna_launch_intent(actor, project_id, request.get_json(silent=True))


@device_connections_bp.route('/<project_id>/local-devices/luna-installation', methods=['GET', 'POST'])
@project_session('device_connections')
def luna_installation(service, actor, project_id):
    local_request()
    # The read receipt includes a private local executable path. Reject an
    # explicitly foreign origin even though ordinary GETs need no CSRF token.
    origin = request.headers.get('Origin')
    if origin is not None and origin.rstrip('/') != request.host_url.rstrip('/'):
        raise EditError('sign_in_required', 'Direct same-origin local connection required')
    if request.method == 'GET':
        empty_body()
        return service.luna_status(actor, project_id)
    empty_body()
    return service.luna_select(actor, project_id)
