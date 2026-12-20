"""An explicit local administrator gesture, never a path or shell command API."""
import json
import re
import sqlite3

from flask import Blueprint, Response, current_app, jsonify, request, session
from werkzeug.exceptions import RequestEntityTooLarge

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.services.projects import ProjectError


game_launch_bp = Blueprint('game_launch_v1', __name__, url_prefix='/api/v1/projects')


def runtime():
    return current_app.extensions['scriptneko']


def protected(handler):
    handler._access_policy = 'authenticated-service'
    handler._authorizes_before_body = True
    return handler


@game_launch_bp.before_app_request
def boundary():
    if request.blueprint != 'game_launch_v1':
        return
    request.max_content_length = 1024
    host = runtime()
    host.game_asset_projects.authorize(session.get('user_id'), request.view_args['project_id'])
    if request.endpoint != 'game_launch_v1.current' and not host.direct_loopback():
        raise GameAssetError('forbidden', 'Direct local connection required')
    # Same-site/different-origin browser requests must not operate local code.
    origin = request.headers.get('Origin')
    expected = request.host_url.rstrip('/')
    if ((origin is not None and origin != expected)
            or (request.method != 'GET' and origin != expected)):
        raise GameAssetError('forbidden', 'Same-origin browser request required')
    fetch_site = request.headers.get('Sec-Fetch-Site')
    allowed = {'same-origin', 'none'} if request.method == 'GET' else {'same-origin'}
    if fetch_site is not None and fetch_site not in allowed:
        raise GameAssetError('forbidden', 'Same-origin browser request required')
    if request.args:
        raise GameAssetError('invalid', 'Local game launch resources do not accept query parameters')
    operation_id = request.view_args.get('operation_id')
    if operation_id is not None and re.fullmatch(r'[a-f0-9]{32}', operation_id) is None:
        raise GameAssetError('invalid', 'Canonical operation_id required')
    if request.method == 'GET' and request.get_data():
        raise GameAssetError('invalid', 'Local game launch reads do not accept a request body')


def body(*fields):
    value = request.get_json(silent=True)
    if request.mimetype != 'application/json' or type(value) is not dict or set(value) != set(fields):
        raise GameAssetError('invalid', 'Supply exactly the documented local game command fields as JSON')
    if fields:
        identity = value['operation_id']
        if type(identity) is not str or re.fullmatch(r'[a-f0-9]{32}', identity) is None:
            raise GameAssetError('invalid', 'Canonical operation_id required')
    if 'location_revision' in fields and (type(value['location_revision']) is not str
                                        or re.fullmatch(r'[a-f0-9]{64}', value['location_revision']) is None):
        raise GameAssetError('invalid', 'Current game installation revision required')
    return value


@game_launch_bp.errorhandler(GameAssetError)
@game_launch_bp.errorhandler(ProjectError)
def failure(error):
    status = {'not_found': 404, 'unauthenticated': 401, 'forbidden': 403,
              'conflict': 409, 'operation_conflict': 409, 'source_changed': 409, 'directory_changed': 409, 'location_changed': 409,
              'uncertain': 409, 'busy': 409, 'limit': 429, 'unavailable': 503,
              'unsupported': 503}.get(error.code, 400)
    return jsonify(success=False, code=error.code, error=str(error)), status


@game_launch_bp.errorhandler(OSError)
@game_launch_bp.errorhandler(sqlite3.Error)
def storage_failure(_):
    runtime().error_logger.error('local_game_launch_storage_unavailable')
    return jsonify(success=False, code='unavailable', error='Local game launch storage is unavailable'), 503


@game_launch_bp.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return jsonify(success=False, code='limit', error='Local game command exceeds its limit'), 413


@game_launch_bp.after_request
def private_response(response):
    response.headers['Cache-Control'] = 'private,no-store'
    return response


@game_launch_bp.get('/<project_id>/game-installation')
@protected
def current(project_id):
    if not runtime().direct_loopback():
        return jsonify(success=True, available=False, directory=None, executable=None, revision=None, application=None)
    return jsonify(runtime().game_launcher.location(session.get('user_id'), project_id) |
                   {'application': runtime().game_applications.latest(session.get('user_id'), project_id)})


@game_launch_bp.delete('/<project_id>/game-installation/executable')
@protected
def clear(project_id):
    body()
    runtime().game_launcher.clear(session.get('user_id'), project_id)
    return jsonify(runtime().game_launcher.location(session.get('user_id'), project_id) |
                   {'application': runtime().game_applications.latest(session.get('user_id'), project_id)})


@game_launch_bp.post('/<project_id>/game-installation/executable-selections')
@protected
def select(project_id):
    values = body('operation_id')
    result = runtime().game_launcher.select(session.get('user_id'), project_id, values['operation_id'])
    return jsonify(result), 202 if result['state'] == 'selecting' else 200


@game_launch_bp.post('/<project_id>/game-installation/launches')
@protected
def launch(project_id):
    values = body('operation_id', 'location_revision')
    result = runtime().game_launcher.launch(session.get('user_id'), project_id, values['operation_id'], expected_revision=values['location_revision'])
    return jsonify(result), 202 if result['state'] == 'launching' else 200


@game_launch_bp.get('/<project_id>/game-installation/operations/<operation_id>')
@protected
def status(project_id, operation_id):
    return jsonify(runtime().game_launcher.status(session.get('user_id'), project_id, operation_id))


@game_launch_bp.get('/<project_id>/game-installation/operations/<operation_id>/events')
@protected
def events(project_id, operation_id):
    host, actor = runtime(), session.get('user_id')
    owner = host.game_launcher
    owner.status(actor, project_id, operation_id)

    def stream():
        try:
            for receipt in owner.events(actor, project_id, operation_id):
                host.game_asset_projects.authorize(actor, project_id)
                if receipt is None:
                    yield ': heartbeat\n\n'
                else:
                    yield 'event: progress\ndata: ' + json.dumps(receipt, ensure_ascii=False) + '\n\n'
        except (GameAssetError, ProjectError) as error:
            yield 'event: revoked\ndata: ' + json.dumps({'code': error.code}) + '\n\n'

    response = Response(stream(), mimetype='text/event-stream')
    response.headers.update({'Cache-Control': 'private,no-store', 'X-Accel-Buffering': 'no',
                             'X-Content-Type-Options': 'nosniff'})
    return response


@game_launch_bp.post('/<project_id>/game-installation/directory-selections')
@protected
def select_directory(project_id):
    values = body('operation_id')
    result = runtime().game_launcher.select_directory(session.get('user_id'), project_id, values['operation_id'])
    return jsonify(result), 202 if result['state'] == 'selecting' else 200


@game_launch_bp.post('/<project_id>/game-installation/applications')
@protected
def apply_translation(project_id):
    values = body('operation_id', 'backup', 'location_revision', 'launch_game', 'include_images')
    if any(type(values[name]) is not bool for name in ('backup', 'launch_game', 'include_images')):
        raise GameAssetError('invalid', 'Explicit boolean backup, launch and graphics choices required')
    result = runtime().game_applications.begin(session.get('user_id'), project_id, values['operation_id'],
                                               location_revision=values['location_revision'], backup=values['backup'], launch_game=values['launch_game'],
                                               include_images=values['include_images'])
    return jsonify(result), 202 if result['state'] in ('preparing', 'running', 'launching') else 200


@game_launch_bp.post('/<project_id>/game-installation/recoveries')
@protected
def recover_application(project_id):
    values = body('operation_id', 'location_revision')
    result = runtime().game_applications.begin(session.get('user_id'), project_id, values['operation_id'],
                                               location_revision=values['location_revision'], recover=True)
    return jsonify(result), 202 if result['state'] in ('preparing', 'running') else 200


@game_launch_bp.get('/<project_id>/game-installation/applications/<operation_id>')
@protected
def application_status(project_id, operation_id):
    return jsonify(runtime().game_applications.status(session.get('user_id'), project_id, operation_id))


@game_launch_bp.post('/<project_id>/game-installation/applications/<operation_id>/cancel')
@protected
def cancel_application(project_id, operation_id):
    body()
    result = runtime().game_applications.cancel(session.get('user_id'), project_id, operation_id)
    return jsonify(result), 202 if result['state'] in ('preparing', 'running') else 200


@game_launch_bp.get('/<project_id>/game-installation/applications/<operation_id>/events')
@protected
def application_events(project_id, operation_id):
    host, actor = runtime(), session.get('user_id')
    owner = host.game_applications
    owner.status(actor, project_id, operation_id)

    def stream():
        try:
            for receipt in owner.events(actor, project_id, operation_id):
                host.game_asset_projects.authorize(actor, project_id)
                if receipt is None:
                    yield ': heartbeat\n\n'
                else:
                    yield 'event: progress\ndata: ' + json.dumps(receipt, ensure_ascii=False) + '\n\n'
        except (GameAssetError, ProjectError) as error:
            yield 'event: revoked\ndata: ' + json.dumps({'code': error.code}) + '\n\n'

    response = Response(stream(), mimetype='text/event-stream')
    response.headers.update({'Cache-Control': 'private,no-store', 'X-Accel-Buffering': 'no',
                             'X-Content-Type-Options': 'nosniff'})
    return response
