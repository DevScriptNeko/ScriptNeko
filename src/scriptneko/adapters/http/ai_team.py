"""Authenticated, bounded proposal workflow over canonical project services."""
from functools import wraps
import sqlite3

from flask import Blueprint, Response, current_app, jsonify, request, session

from scriptneko.sdk import PluginError
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.projects import ProjectError

ai_team_bp = Blueprint('ai_team_v1', __name__, url_prefix='/api/v1/projects')
MAX_BODY = 1024 * 1024
STATUS = dict(invalid=400, input=400, sign_in_required=401, unauthenticated=401,
    forbidden=403, role=403, not_found=404, locked=423, conflict=409,
    operation_conflict=409, state=409, confirmation=409, budget=409,
    context_changed=409, source_changed=409, provider_changed=409, disabled=403,
    role_forbidden=403, precondition=428, too_large=413, capacity=413, unavailable=503)


def install_limits(app):
    """Bound chunked bodies before the shared CSRF parser can consume them."""
    @app.before_request
    def body_limit():
        if request.blueprint == 'ai_team_v1':
            request.max_content_length = MAX_BODY


def team_request(*, admin=False, query=()):
    def decorate(function):
        @wraps(function)
        def handle(project_id, **kwargs):
            runtime = current_app.extensions['scriptneko']
            uid = session.get('user_id')
            try:
                runtime.ai_team.authorize(uid, project_id, admin=admin)
                if (set(request.args) - set(query)
                        or any(len(request.args.getlist(key)) != 1 for key in request.args)):
                    raise EditError('invalid', 'Unsupported AI team query parameters')
                body = None
                if request.method in {'POST', 'PATCH'}:
                    if request.content_length and request.content_length > MAX_BODY:
                        raise EditError('too_large', 'AI team request is too large')
                    # A max-limited unknown-length stream can stop exactly at
                    # its limit without raising. Reject that truncated prefix
                    # before the silent JSON parser can turn it into a 400.
                    if len(request.get_data(cache=True)) >= MAX_BODY:
                        raise EditError('too_large', 'AI team request is too large')
                    body = request.get_json(silent=True) if request.is_json else None
                    if type(body) is not dict:
                        raise EditError('invalid', 'A JSON object is required')
                result=function(runtime,uid,project_id,body,**kwargs)
                return result if isinstance(result,Response) else jsonify(result)
            except (EditError, ProjectError) as error:
                return jsonify(success=False, code=error.code, error=str(error)), STATUS.get(error.code, 400)
            except PluginError:
                return jsonify(success=False, code='input',
                    error='Check enabled AI team providers and their settings'), 400
            except sqlite3.Error:
                return jsonify(success=False, code='unavailable',
                    error='AI team storage is unavailable; retry the same operation'), 503
        handle._access_policy = 'authenticated-service'
        handle._authorizes_before_body = True
        return handle
    return decorate


@ai_team_bp.get('/<project_id>/ai-team/config')
@team_request()
def configuration(runtime, uid, project_id, body):
    result = runtime.ai_team.configuration(uid, project_id)
    result['providers'] = runtime.ai_team_provider.describe()
    return result


@ai_team_bp.patch('/<project_id>/ai-team/config')
@team_request(admin=True)
def configure(runtime, uid, project_id, body):
    result = runtime.ai_team.configure(uid, project_id, body)
    result['providers'] = runtime.ai_team_provider.describe()
    return result


@ai_team_bp.get('/<project_id>/ai-team/runs')
@team_request(query=('limit', 'offset', 'kind'))
def runs(runtime, uid, project_id, body):
    values = {}
    for key, default in (('limit', 20), ('offset', 0)):
        raw = request.args.get(key, str(default))
        if not raw.isascii() or not raw.isdecimal():
            raise EditError('invalid', 'Pagination requires nonnegative integers')
        values[key] = int(raw) if len(raw) <= 9 else -1
    if 'kind' in request.args:
        values['kind'] = request.args['kind']
    return runtime.ai_team.runs(uid, project_id, **values)


@ai_team_bp.get('/<project_id>/ai-team/graphics/config')
@team_request()
def graphics_configuration(runtime, uid, project_id, body):
    result = runtime.graphic_ai_workflow.configuration(uid, project_id)
    result.update(runtime.graphic_ai_provider.describe())
    return result


@ai_team_bp.patch('/<project_id>/ai-team/graphics/config')
@team_request(admin=True)
def graphics_configure(runtime, uid, project_id, body):
    result = runtime.graphic_ai_workflow.configure(uid, project_id, body)
    result.update(runtime.graphic_ai_provider.describe())
    return result


@ai_team_bp.post('/<project_id>/ai-team/graphics/runs')
@team_request(admin=True)
def graphics_start(runtime, uid, project_id, body):
    return runtime.graphic_ai_workflow.start(uid, project_id, body)


@ai_team_bp.post('/<project_id>/ai-team/runs')
@team_request(admin=True)
def start(runtime, uid, project_id, body):
    return runtime.ai_team.start(uid, project_id, body)


@ai_team_bp.get('/<project_id>/ai-team/runs/<run_id>')
@team_request()
def detail(runtime, uid, project_id, body, run_id):
    return runtime.ai_team.read(uid, project_id, run_id)


@ai_team_bp.get('/<project_id>/ai-team/runs/<run_id>/attempts/<attempt_id>')
@team_request()
def attempt(runtime, uid, project_id, body, run_id, attempt_id):
    return runtime.ai_team.read_attempt(uid, project_id, run_id, attempt_id)


@ai_team_bp.get('/<project_id>/ai-team/runs/<run_id>/graphics/<graphic_id>')
@team_request()
def graphic_item(runtime, uid, project_id, body, run_id, graphic_id):
    return runtime.graphic_ai_workflow.read_item(uid, project_id, run_id, graphic_id)


@ai_team_bp.get('/<project_id>/ai-team/runs/<run_id>/prepared-images/<graphic_id>')
@team_request()
def prepared_image(runtime,uid,project_id,body,run_id,graphic_id):
    data,mime,_=runtime.ai_team.prepared_image(uid,project_id,run_id,graphic_id)
    response=Response(data,mimetype=mime)
    response.headers.update({'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff',
        'Content-Security-Policy':"default-src 'none'; sandbox"})
    return response


@ai_team_bp.post('/<project_id>/ai-team/runs/<run_id>/control')
@team_request(admin=True)
def control(runtime, uid, project_id, body, run_id):
    return runtime.ai_team.control(uid, project_id, run_id, body)


@ai_team_bp.post('/<project_id>/ai-team/proposals/<proposal_id>/task')
@team_request()
def task(runtime, uid, project_id, body, proposal_id):
    return runtime.ai_team.task(uid, project_id, proposal_id, body)
