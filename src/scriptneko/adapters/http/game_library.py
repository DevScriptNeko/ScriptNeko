"""Session/CSRF local discovery; opaque IDs never confer remote file access."""
from functools import wraps
import sqlite3

from flask import Blueprint, Response, current_app, jsonify, request, session
from werkzeug.exceptions import RequestEntityTooLarge

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.services.projects import ProjectError

game_library_bp = Blueprint('game_library_v1', __name__, url_prefix='/api/v1/local-game-library')


def service():
    return current_app.extensions['scriptneko'].game_library


@game_library_bp.before_app_request
def boundary():
    if request.blueprint != 'game_library_v1':
        return
    request.max_content_length = 16 * 1024
    service().authorize(session.get('user_id'))
    if request.endpoint != 'game_library_v1.capabilities' and not current_app.extensions['scriptneko'].direct_loopback():
        raise GameAssetError('forbidden', 'Direct local connection required')
    if request.args:
        raise GameAssetError('invalid', 'Local library resources do not accept query parameters')


def protected(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        return handler(*args, **kwargs)
    wrapped._access_policy = 'authenticated-service'
    wrapped._authorizes_before_body = True
    return wrapped


def body(fields=(), *, optional=()):
    value = request.get_json(silent=True)
    if request.mimetype != 'application/json' or type(value) is not dict or set(value) - set(optional) != set(fields):
        raise GameAssetError('invalid', 'Supply exactly the documented local selection fields as JSON')
    return value


@game_library_bp.errorhandler(GameAssetError)
@game_library_bp.errorhandler(ProjectError)
def failure(error):
    status = {'not_found': 404, 'unauthenticated': 401, 'forbidden': 403, 'conflict': 409,
              'lineage': 409, 'source_changed': 409, 'profile_changed': 409, 'version': 409,
              'plugin_unavailable': 409, 'patch_unavailable': 409,
              'disk_space': 507, 'limit': 429, 'unavailable': 503}.get(error.code, 400)
    return jsonify(success=False, code=error.code, error=str(error)), status


@game_library_bp.errorhandler(OSError)
@game_library_bp.errorhandler(sqlite3.Error)
def storage_failure(error):
    # Error text from the OS can contain private absolute library paths.
    return jsonify(success=False, code='unavailable', error='Local library metadata is unavailable'), 503


@game_library_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return jsonify(success=False, code='limit', error='Local library command exceeds its limit'), 413


@game_library_bp.get('/capabilities')
@protected
def capabilities():
    local = current_app.extensions['scriptneko'].direct_loopback() and service().available()
    return jsonify(success=True, available=local, stores=['steam', 'gog', 'epic'] if local else [])


@game_library_bp.post('/scan')
@protected
def scan():
    body()
    return jsonify(service().scan(session.get('user_id')))


@game_library_bp.get('/installations/<identity>/cover')
@protected
def cover(identity):
    data, mime, digest = service().cover(session.get('user_id'), identity)
    response = Response(data, mimetype=mime)
    response.headers.update({'Cache-Control': 'private,no-store',
                             'X-Content-Type-Options': 'nosniff'})
    response.set_etag(digest)
    return response


@game_library_bp.post('/detections')
@protected
def detect():
    values = body(('installation_id',))
    return jsonify(service().detect(session.get('user_id'), values['installation_id'])), 202


@game_library_bp.get('/detections/<identity>')
@protected
def status(identity):
    return jsonify(service().status(session.get('user_id'), identity))


@game_library_bp.delete('/detections/<identity>')
@protected
def cancel(identity):
    body()
    return jsonify(service().cancel(session.get('user_id'), identity))


@game_library_bp.get('/detections/<identity>/events')
@protected
def events(identity):
    actor_id = session.get('user_id')
    owner = service()
    owner.status(actor_id, identity)
    response = Response(owner.events(actor_id, identity), mimetype='text/event-stream')
    response.headers.update({'Cache-Control': 'private,no-store', 'X-Accel-Buffering': 'no',
                             'X-Content-Type-Options': 'nosniff'})
    return response


@game_library_bp.post('/activate')
@protected
def activate():
    values = body(('selection_id',))
    identity = (session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))
    return jsonify(service().activate(identity, values['selection_id']))


@game_library_bp.post('/content')
@protected
def content():
    values = body(('selection_id',), optional=('progress_only',))
    if type(values.get('progress_only', False)) is not bool:
        raise GameAssetError('invalid', 'Expected a boolean progress flag')
    method = service().media_progress if values.get('progress_only') else service().content
    return jsonify(method(session.get('user_id'), values['selection_id']))


@game_library_bp.post('/imports')
@protected
def start_import():
    values = body(('selection_id', 'operation_id', 'name', 'folder', 'source_locale', 'target_locale', 'import_kinds'),
                  optional=('videos',))
    result = service().start_import(session.get('user_id'), values)
    return jsonify(result), 200 if result['state'] == 'ready' else 202
