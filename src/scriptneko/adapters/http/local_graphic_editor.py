"""Local administrator gestures, never a public native command/path endpoint."""
import json
import sqlite3
from flask import Blueprint, Response, current_app, jsonify, request, session
from werkzeug.exceptions import RequestEntityTooLarge

from scriptneko.domain.project_graphics import fields, identity, revision
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.projects import ProjectError
from .project_graphics import command


local_graphic_editor_bp=Blueprint('local_graphic_editor_v1',__name__,url_prefix='/api/v1/projects')
STATUS=dict(sign_in_required=401,unauthenticated=401,forbidden=403,role_forbidden=403,not_found=404,
    disabled=409,state=409,conflict=409,operation_conflict=409,busy=409,too_large=413,unavailable=503)


@local_graphic_editor_bp.before_request
def boundary():
    # App-wide transport/session/CSRF guards run before project or local-device
    # checks. Body validation skips these marked adapters until this boundary.
    if request.blueprint!='local_graphic_editor_v1':
        return
    request.max_content_length=2048
    host=current_app.extensions['scriptneko']
    uid=session.get('user_id')
    project=request.view_args['project_id']
    identity(project)
    host.game_asset_projects.authorize(uid,project)
    host.project_graphics.authorize(Actor(uid),project,'edit')
    if request.endpoint!='local_graphic_editor_v1.overview' and not host.direct_loopback():
        raise EditError('forbidden','Direct local connection required')
    origin=request.headers.get('Origin')
    expected=request.host_url.rstrip('/')
    if ((origin is not None and origin!=expected) or (request.method!='GET' and origin!=expected)):
        raise EditError('forbidden','Same-origin browser request required')
    allowed={'same-origin','none'} if request.method=='GET' else {'same-origin'}
    if request.headers.get('Sec-Fetch-Site') is not None and request.headers['Sec-Fetch-Site'] not in allowed:
        raise EditError('forbidden','Same-origin browser request required')
    if request.args:
        raise EditError('invalid','Local image editing does not accept query parameters')
    for key in ('operation_id','session_id'):
        if key in request.view_args:
            identity(request.view_args[key])
    if request.method=='GET' and request.get_data():
        raise EditError('invalid','Local image reads do not accept a request body')


def protected(function):
    function._access_policy='authenticated-service'
    function._authorizes_before_body=True
    return function


def service():
    return current_app.extensions['scriptneko'].local_graphic_editor


def values(*required):
    result=command()
    fields(result,set(required),set(required))
    for name in ('operation_id','graphic_id','version_id','expected_source_version_id'):
        if name in result:
            identity(result[name])
    if 'expected_graphic_revision' in result:
        revision(result['expected_graphic_revision'])
    return result


@local_graphic_editor_bp.errorhandler(EditError)
@local_graphic_editor_bp.errorhandler(ProjectError)
def error_response(error):
    return dict(success=False,code=error.code,error=str(error)),STATUS.get(error.code,400)


@local_graphic_editor_bp.errorhandler(OSError)
@local_graphic_editor_bp.errorhandler(sqlite3.Error)
def storage_error(_):
    current_app.extensions['scriptneko'].error_logger.error('local_image_editor_unavailable')
    return dict(success=False,code='unavailable',error='Local image editor is unavailable'),503


@local_graphic_editor_bp.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return dict(success=False,code='too_large',error='Local image command exceeds limit'),413


@local_graphic_editor_bp.after_request
def private_response(response):
    response.headers['Cache-Control']='private,no-store'
    return response


def response(receipt):
    return jsonify(receipt),202 if receipt['state'] in {'selecting','opening','importing','discarding'} else 200


@local_graphic_editor_bp.get('/<project_id>/graphics/local-editor')
@protected
def overview(project_id):
    if not current_app.extensions['scriptneko'].direct_loopback():
        return dict(success=True,available=False,program=None)
    return service().overview(session.get('user_id'),project_id)


@local_graphic_editor_bp.post('/<project_id>/graphics/local-editor/program-selections')
@protected
def select(project_id):
    body=values('operation_id')
    return response(service().select(session.get('user_id'),project_id,body['operation_id']))


@local_graphic_editor_bp.post('/<project_id>/graphics/local-editor/sessions')
@protected
def open_session(project_id):
    body=values('operation_id','graphic_id','version_id','expected_graphic_revision','expected_source_version_id')
    return response(service().open(session.get('user_id'),project_id,body))


@local_graphic_editor_bp.get('/<project_id>/graphics/local-editor/operations/<operation_id>')
@protected
def operation(project_id,operation_id):
    return service().status(session.get('user_id'),project_id,operation_id)


@local_graphic_editor_bp.post('/<project_id>/graphics/local-editor/sessions/<session_id>/imports')
@protected
def import_session(project_id,session_id):
    body=values('operation_id')
    return response(service().import_saved(session.get('user_id'),project_id,session_id,body['operation_id']))


@local_graphic_editor_bp.post('/<project_id>/graphics/local-editor/sessions/<session_id>/discard')
@protected
def discard_session(project_id,session_id):
    body=values('operation_id')
    return response(service().discard(session.get('user_id'),project_id,session_id,body['operation_id']))


@local_graphic_editor_bp.get('/<project_id>/graphics/local-editor/operations/<operation_id>/events')
@protected
def events(project_id,operation_id):
    host=current_app.extensions['scriptneko']
    owner,uid=service(),session.get('user_id')
    owner.status(uid,project_id,operation_id)
    def stream():
        try:
            for receipt in owner.events(uid,project_id,operation_id):
                host.game_asset_projects.authorize(uid,project_id)
                host.project_graphics.authorize(Actor(uid),project_id,'edit')
                yield ': heartbeat\n\n' if receipt is None else 'event: progress\ndata: '+json.dumps(receipt,ensure_ascii=False)+'\n\n'
        except (EditError,ProjectError) as error:
            yield 'event: revoked\ndata: '+json.dumps({'code':error.code})+'\n\n'
    result=Response(stream(),mimetype='text/event-stream')
    result.headers.update({'Cache-Control':'private,no-store','X-Accel-Buffering':'no','X-Content-Type-Options':'nosniff'})
    return result
