"""Authenticated patch release preparation and private downloadable packages."""
import sqlite3
import re

from flask import Blueprint, Response, current_app, jsonify, request, send_file, session
from werkzeug.exceptions import RequestEntityTooLarge

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_patches.errors import PatchError
from scriptneko.services.projects import ProjectError

game_patches_bp = Blueprint('game_patches_v1', __name__, url_prefix='/api/v1')


def service():
    return current_app.extensions['scriptneko'].game_patch_releases


def protected(function):
    function._access_policy = 'authenticated-service'
    function._authorizes_before_body = True
    return function


@game_patches_bp.before_request
def limits():
    # Authority is checked before parsing even the banner/base64 request body.
    service().imports.authorize(session.get('user_id'), request.view_args.get('project_id'))
    request.max_content_length = {
        'game_patches_v1.prepare': 4 * 1024**2,
        'game_patches_v1.begin_files': 32 * 1024**2,
        'game_patches_v1.file_part': 4 * 1024**2,
    }.get(request.endpoint, 64 * 1024)


@game_patches_bp.after_request
def private(response):
    response.headers.update({'Cache-Control': 'private,no-store', 'X-Content-Type-Options': 'nosniff'})
    return response


@game_patches_bp.errorhandler(GameAssetError)
@game_patches_bp.errorhandler(PatchError)
@game_patches_bp.errorhandler(ProjectError)
def failure(error):
    status = {'not_found': 404, 'unauthenticated': 401, 'forbidden': 403,
              'conflict': 409, 'busy': 409, 'not_ready': 409,
              'source_changed': 409, 'snapshot_changed': 409, 'lineage': 409,
              'output_changed': 409, 'upload_changed': 409, 'cancelled': 409, 'limit': 413,
              'unsupported': 409, 'runtime_unavailable': 409,
              'unavailable': 503, 'disk_space': 507}.get(error.code, 400)
    if error.code in ('unauthenticated', 'forbidden', 'not_found'):
        return jsonify(success=False, code=error.code, error=str(error)), status
    from scriptneko.adapters.native_failure_details import capture_failure
    detail = capture_failure(current_app.extensions['scriptneko'], error)
    return jsonify(success=False, code=detail['code'], error=detail['message'],
                   diagnostic=detail | {'phase': 'admission', 'legacy': False}), status


@game_patches_bp.errorhandler(RequestEntityTooLarge)
def too_large(_error):
    return jsonify(success=False, code='limit', error='Patch release request exceeds limit'), 413


@game_patches_bp.errorhandler(sqlite3.Error)
@game_patches_bp.errorhandler(OSError)
def storage_failure(_error):
    current_app.extensions['scriptneko'].error_logger.error('game_patch_http_storage_unavailable')
    return jsonify(success=False, code='unavailable', error='Patch release storage is unavailable'), 503


@game_patches_bp.post('/projects/<project_id>/game-patch-files/<upload_id>')
@protected
def begin_files(project_id, upload_id):
    if request.args or request.mimetype != 'application/json':
        raise GameAssetError('invalid', 'Supply additional patch file declarations as JSON')
    return jsonify(service().files.begin(session.get('user_id'), project_id, upload_id,
                                        request.get_json(silent=True)))


@game_patches_bp.get('/projects/<project_id>/game-patch-files/<upload_id>')
@protected
def files_status(project_id, upload_id):
    if request.args or request.get_data():
        raise GameAssetError('invalid', 'Additional file status does not accept parameters or a body')
    return jsonify(service().files.status(session.get('user_id'), project_id, upload_id))


@game_patches_bp.put('/projects/<project_id>/game-patch-files/<upload_id>/files/<int:index>')
@protected
def file_part(project_id, upload_id, index):
    owner, actor = service(), session.get('user_id')
    owner.files._owned(actor, project_id, upload_id)
    if (set(request.args) != {'offset'} or len(request.args.getlist('offset')) != 1
            or re.fullmatch(r'0|[1-9][0-9]{0,10}', request.args['offset']) is None
            or request.mimetype != 'application/octet-stream'):
        raise GameAssetError('invalid', 'Supply one binary additional file part and canonical offset')
    return jsonify(owner.files.part(actor, project_id, upload_id, index, int(request.args['offset']),
                                   request.get_data(cache=False)))


@game_patches_bp.post('/projects/<project_id>/game-patch-files/<upload_id>/seal')
@protected
def seal_files(project_id, upload_id):
    owner, actor = service(), session.get('user_id')
    owner.files._owned(actor, project_id, upload_id)
    if request.args or request.mimetype != 'application/json' or request.get_json(silent=True) != {}:
        raise GameAssetError('invalid', 'Supply an empty JSON object to seal additional patch files')
    value = owner.files.seal(actor, project_id, upload_id)
    return jsonify(value), 202 if value['state'] == 'sealing' else 200


@game_patches_bp.delete('/projects/<project_id>/game-patch-files/<upload_id>')
@protected
def cancel_files(project_id, upload_id):
    owner, actor = service(), session.get('user_id')
    owner.files._owned(actor, project_id, upload_id)
    if request.args or request.get_data():
        raise GameAssetError('invalid', 'Removing additional patch files does not accept parameters or a body')
    return jsonify(owner.files.cancel(actor, project_id, upload_id))


@game_patches_bp.post('/projects/<project_id>/game-patches')
@protected
def prepare(project_id):
    if request.args or request.mimetype != 'application/json':
        raise GameAssetError('invalid', 'Supply patch release settings as JSON')
    value = service().prepare(session.get('user_id'), project_id, request.get_json(silent=True))
    return jsonify(value), 200 if value['state'] in ('ready', 'failed', 'cancelled') else 202


@game_patches_bp.get('/projects/<project_id>/game-patches/<operation_id>')
@protected
def status(project_id, operation_id):
    if request.args or request.get_data():
        raise GameAssetError('invalid', 'Patch status does not accept parameters or a body')
    return jsonify(service().status(session.get('user_id'), project_id, operation_id))


@game_patches_bp.post('/projects/<project_id>/game-patches/<operation_id>/cancel')
@protected
def cancel(project_id, operation_id):
    owner = service()
    actor = session.get('user_id')
    owner._owned(actor, project_id, operation_id)
    if request.args or request.mimetype != 'application/json' or request.get_json(silent=True) != {}:
        raise GameAssetError('invalid', 'Supply an empty JSON object to cancel the patch release')
    return jsonify(owner.cancel(actor, project_id, operation_id))


@game_patches_bp.get('/projects/<project_id>/game-patches/<operation_id>/diagnostics')
@protected
def diagnostics(project_id, operation_id):
    owner, actor = service(), session.get('user_id')
    owner._owned(actor, project_id, operation_id)
    if request.args or request.get_data():
        raise GameAssetError('invalid', 'Patch diagnostics do not accept parameters or a body')
    return jsonify(owner.diagnostics(actor, project_id, operation_id))


@game_patches_bp.get('/projects/<project_id>/game-patches/<operation_id>/events')
@protected
def events(project_id, operation_id):
    if request.args or request.get_data():
        raise GameAssetError('invalid', 'Patch events do not accept parameters or a body')
    owner, actor = service(), session.get('user_id')
    owner.status(actor, project_id, operation_id)
    response = Response(owner.events(actor, project_id, operation_id), mimetype='text/event-stream')
    response.headers['X-Accel-Buffering'] = 'no'
    return response


@game_patches_bp.get('/projects/<project_id>/game-patches/<operation_id>/download')
@protected
def download(project_id, operation_id):
    if request.args or request.get_data():
        raise GameAssetError('invalid', 'Patch downloads do not accept parameters or a body')
    path, evidence = service().download(session.get('user_id'), project_id, operation_id)
    return send_file(path, mimetype='application/zip', as_attachment=True,
                     download_name=evidence['filename'], etag=evidence['sha256'], max_age=0)
