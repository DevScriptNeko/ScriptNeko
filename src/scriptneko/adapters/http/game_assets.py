"""Admin-only native imports use bounded resumable parts over ordinary WSGI."""
import json
import re
import sqlite3

from flask import Blueprint, Response, current_app, jsonify, request, send_file, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.services.projects import ProjectError

game_assets_bp = Blueprint('game_assets_v1', __name__, url_prefix='/api/v1')


@game_assets_bp.before_app_request
def limits():
    if request.blueprint != 'game_assets_v1':
        return
    # Keep the server's global 64 MiB transport ceiling. Native files are split
    # into 8 MiB requests, so WSGI never spools an unauthenticated 16 GiB body.
    current_app.extensions['scriptneko'].game_asset_projects.authorize(session.get('user_id'))
    limits_by_endpoint = {
        'game_assets_v1.resolve_profiles': 1024**2,
        'game_assets_v1.part': 8 * 1024**2,
        # 8192 portable source names may each occupy 1024 UTF-8 bytes. Allow
        # JSON escaping too; semantic limits still apply after parsing.
        'game_assets_v1.upload': 64 * 1024**2,
    }
    request.max_content_length = limits_by_endpoint.get(request.endpoint, 64 * 1024)


def protected(function):
    function._access_policy = 'authenticated-service'
    function._authorizes_before_body = True
    return function


@game_assets_bp.errorhandler(GameAssetError)
@game_assets_bp.errorhandler(ProjectError)
def failure(error):
    code = error.code
    status = {'not_found': 404, 'unauthenticated': 401, 'forbidden': 403, 'conflict': 409,
              'version': 409, 'plugin_unavailable': 409, 'patch_unavailable': 409, 'disk_space': 507, 'limit': 413,
              'lineage': 409, 'snapshot_changed': 409, 'project_changed': 409,
              'output_changed': 409, 'source_changed': 409, 'unsupported_filesystem': 409,
              'upload_changed': 409,
              'operation_conflict': 409,
              'publication_started': 409, 'cancelled': 409,
              'unavailable': 503}.get(code, 400)
    if code in ('unauthenticated', 'forbidden', 'not_found'):
        return jsonify(success=False, code=code, error=str(error)), status
    from scriptneko.adapters.native_failure_details import capture_failure
    detail = capture_failure(current_app.extensions['scriptneko'], error)
    return jsonify(success=False, code=detail['code'], error=detail['message'],
                   diagnostic=detail | {'phase': 'admission', 'legacy': False}), status


@game_assets_bp.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return jsonify(success=False, code='limit', error='Native import request exceeds limit'), 413


@game_assets_bp.errorhandler(sqlite3.Error)
@game_assets_bp.errorhandler(OSError)
def storage_failure(_):
    current_app.extensions['scriptneko'].error_logger.error('native_http_storage_unavailable')
    return jsonify(success=False, code='unavailable',
        error='Native storage unavailable; inspect the same operation before retrying'), 503


def service():
    return current_app.extensions['scriptneko'].game_asset_projects


@game_assets_bp.get('/game-assets/profiles')
@protected
def profiles():
    if list(request.args.items(multi=True)) == [('discover', '1')]:
        from scriptneko.adapters.folder_discovery import anchors
        return jsonify(anchors(service().runtime.plugins))
    if request.args:
        raise GameAssetError('invalid', 'Profile catalog does not accept query parameters')
    return jsonify(service().profiles(session.get('user_id')))


def _folder_body():
    if request.args or request.mimetype != 'application/json':
        raise GameAssetError('invalid', 'Expected a JSON profile request')
    return request.get_json(silent=True)


@game_assets_bp.post('/game-assets/profiles/candidates')
@protected
def folder_candidates():
    from scriptneko.adapters.folder_discovery import candidates
    return jsonify(candidates(service().runtime.plugins, _folder_body()))


@game_assets_bp.post('/game-assets/profiles/resolve')
@protected
def resolve_profiles():
    from scriptneko.adapters.folder_discovery import resolve
    return jsonify(resolve(service().runtime.plugins, _folder_body()))


@game_assets_bp.post('/game-assets/profiles/activate')
@protected
def activate_profile():
    from scriptneko.adapters.folder_discovery import activate
    identity = (session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))
    return jsonify(activate(service().runtime, identity, _folder_body()))


@game_assets_bp.post('/game-assets/imports')
@protected
def upload():
    if request.args or request.mimetype != 'application/json':
        raise GameAssetError('invalid', 'Supply the canonical native upload manifest as JSON')
    try:
        result = service().begin(session.get('user_id'), request.get_json(silent=True))
    except sqlite3.Error:
        raise GameAssetError('unavailable', 'Native import storage unavailable; inspect the same operation before retrying') from None
    return jsonify(result), 202 if result['state'] != 'ready' else 200


@game_assets_bp.put('/game-assets/imports/<operation_id>/sources/<path:source_name>/parts/<int:position>')
@protected
def part(operation_id, source_name, position):
    owner = service()
    actor_id = session.get('user_id')
    owner._owned(actor_id, operation_id)
    digest = request.headers.get('X-Part-SHA256', '')
    if request.args or request.mimetype != 'application/octet-stream' or not re.fullmatch('[a-f0-9]{64}', digest):
        raise GameAssetError('invalid', 'Supply one binary part with its X-Part-SHA256 checksum')
    return jsonify(owner.part(actor_id, operation_id, source_name, position,
                              request.get_data(cache=False), digest))


@game_assets_bp.post('/game-assets/imports/<operation_id>/seal')
@protected
def seal(operation_id):
    owner = service()
    actor_id = session.get('user_id')
    owner._owned(actor_id, operation_id)
    if request.args or request.get_json(silent=True) != {}:
        raise GameAssetError('invalid', 'Supply an empty JSON object to seal the native upload')
    result = owner.seal(actor_id, operation_id)
    return jsonify(result), 202 if result['state'] != 'ready' else 200


@game_assets_bp.post('/game-assets/imports/<operation_id>/cancel')
@protected
def cancel(operation_id):
    owner = service()
    actor_id = session.get('user_id')
    owner._owned(actor_id, operation_id)
    if request.args or request.mimetype != 'application/json' or request.get_json(silent=True) != {}:
        raise GameAssetError('invalid', 'Supply an empty JSON object to cancel the native import')
    return jsonify(owner.cancel(actor_id, operation_id))


@game_assets_bp.get('/game-assets/imports/<operation_id>')
@protected
def status(operation_id):
    if request.args:
        raise GameAssetError('invalid', 'Native status does not accept query parameters')
    return jsonify(service().status(session.get('user_id'), operation_id))


@game_assets_bp.get('/game-assets/imports/<operation_id>/events')
@protected
def events(operation_id):
    if request.args:
        raise GameAssetError('invalid', 'Native progress does not accept query parameters')
    actor_id = session.get('user_id')
    owner = service()
    owner.status(actor_id, operation_id)
    response = Response(owner.events(actor_id, operation_id), mimetype='text/event-stream')
    response.headers.update({'Cache-Control': 'private,no-store', 'X-Accel-Buffering': 'no',
                             'X-Content-Type-Options': 'nosniff'})
    return response


@game_assets_bp.get('/projects/<project_id>/game-assets')
@protected
def project_status(project_id):
    if request.args:
        raise GameAssetError('invalid', 'Native project status does not accept query parameters')
    return jsonify(service().project_status(session.get('user_id'), project_id))


@game_assets_bp.post('/projects/<project_id>/game-assets/exports')
@protected
def export(project_id):
    owner = current_app.extensions['scriptneko'].game_asset_exports
    service().authorize(session.get('user_id'), project_id)
    body = request.get_json(silent=True)
    if (request.args or request.mimetype != 'application/json' or type(body) is not dict
            or set(body) != {'operation_id', 'include_images'} or type(body['include_images']) is not bool):
        raise GameAssetError('invalid', 'Supply an export operation_id and explicit boolean graphics choice')
    return jsonify(owner.prepare(session.get('user_id'), project_id, body['operation_id'], include_images=body['include_images'])), 202


@game_assets_bp.post('/projects/<project_id>/game-assets/exports/<operation_id>/cancel')
@protected
def cancel_export(project_id, operation_id):
    owner = current_app.extensions['scriptneko'].game_asset_exports
    actor_id = session.get('user_id')
    owner._owned(actor_id, project_id, operation_id)
    if request.args or request.mimetype != 'application/json' or request.get_json(silent=True) != {}:
        raise GameAssetError('invalid', 'Supply an empty JSON object to cancel the native export')
    response = jsonify(owner.cancel(actor_id, project_id, operation_id))
    response.headers.update({'Cache-Control': 'private,no-store', 'X-Content-Type-Options': 'nosniff'})
    return response


@game_assets_bp.get('/projects/<project_id>/game-assets/application-plan')
@protected
def application_plan(project_id):
    if request.args or request.get_data():
        raise GameAssetError('invalid', 'Native application plans do not accept query parameters or a body')
    result = current_app.extensions['scriptneko'].game_asset_exports.application_plan(
        session.get('user_id'), project_id)
    response = jsonify(result)
    response.headers.update({'Cache-Control': 'private,no-store', 'X-Content-Type-Options': 'nosniff'})
    return response


@game_assets_bp.get('/projects/<project_id>/game-assets/exports/<operation_id>/diagnostics')
@protected
def export_diagnostics(project_id, operation_id):
    owner = current_app.extensions['scriptneko'].game_asset_exports
    actor = session.get('user_id')
    owner._owned(actor, project_id, operation_id)
    if request.args or request.get_data():
        raise GameAssetError('invalid', 'Native export diagnostics do not accept parameters or a body')
    response = jsonify(owner.diagnostics(actor, project_id, operation_id))
    response.headers.update({'Cache-Control': 'private,no-store', 'X-Content-Type-Options': 'nosniff'})
    return response


@game_assets_bp.get('/projects/<project_id>/game-assets/exports/<operation_id>/files/<path:name>')
@protected
def download(project_id, operation_id, name):
    if request.args:
        raise GameAssetError('invalid', 'Native downloads do not accept query parameters')
    path, evidence = current_app.extensions['scriptneko'].game_asset_exports.file(
        session.get('user_id'), project_id, operation_id, name)
    response = send_file(path, mimetype='application/octet-stream', as_attachment=True,
                         download_name=name.rsplit('/', 1)[-1], etag=evidence['sha256'], max_age=0)
    response.headers.update({'Cache-Control': 'private,no-store', 'X-Content-Type-Options': 'nosniff'})
    return response


@game_assets_bp.get('/projects/<project_id>/game-assets/exports/<operation_id>/bundle')
@protected
def bundle(project_id, operation_id):
    if request.args:
        raise GameAssetError('invalid', 'Native downloads do not accept query parameters')
    archive, evidence = current_app.extensions['scriptneko'].game_asset_exports.bundle(
        session.get('user_id'), project_id, operation_id)
    try:
        response = send_file(archive, mimetype='application/zip', as_attachment=True,
                             download_name='scriptneko-native-' + operation_id + '.zip', max_age=0)
        response.content_length = evidence['size']
        response.headers.update({'Cache-Control': 'private,no-store', 'X-Content-Type-Options': 'nosniff',
                                 'X-ScriptNeko-Native-Files': str(evidence['file_count'])})
        response.call_on_close(archive.close)
        return response
    except BaseException:
        archive.close()
        raise
