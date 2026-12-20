"""Private account-owned assistant HTTP. Authentication precedes body parsing."""
from functools import wraps
import hashlib
import sqlite3

from flask import Blueprint, current_app, jsonify, request, session

from scriptneko.sdk import PluginError
from scriptneko.services.edits import EditError

ai_assistant_bp = Blueprint('ai_assistant_v1',__name__,url_prefix='/api/v1/projects')
MAX_BODY = 64*1024
STATUS = dict(sign_in_required=401,unauthenticated=401,forbidden=403,role=403,role_forbidden=403,not_found=404,too_large=413,
    disabled=503,unavailable=503,confirmation=409,operation_conflict=409,operation_retired=409,conflict=409,locked=409,busy=409,budget=409,budget_unreconciled=409,state=409,
    budget_calls=409,budget_tokens=409,budget_request=409,call_limit=409,history_limit=409,output_limit_changed=409,context_too_large=413)


def install_limits(app):
    @app.before_request
    def body_limit():
        if request.blueprint=='ai_assistant_v1':
            request.max_content_length=MAX_BODY


def assistant_request(*,query=()):
    def decorate(function):
        @wraps(function)
        def handle(project_id,**kwargs):
            runtime=current_app.extensions['scriptneko']
            uid=session.get('user_id')
            try:
                runtime.ai_assistant.authorize(uid,project_id)
                if set(request.args)-set(query) or any(len(request.args.getlist(key))!=1 for key in request.args):
                    raise EditError('invalid','Unsupported assistant query')
                body=None
                if request.method=='POST':
                    if request.content_length and request.content_length>MAX_BODY or len(request.get_data(cache=True))>=MAX_BODY:
                        raise EditError('too_large','Assistant request is too large')
                    body=request.get_json(silent=True) if request.is_json else None
                    if type(body) is not dict:
                        raise EditError('invalid','A JSON object is required')
                return jsonify(function(runtime,uid,project_id,body,**kwargs))
            except EditError as error:
                return jsonify(success=False,code=error.code,error=str(error)),STATUS.get(error.code,400)
            except PluginError:
                return jsonify(success=False,code='input',error='Check the enabled provider and its settings'),400
            except sqlite3.Error:
                return jsonify(success=False,code='unavailable',error='Assistant storage is unavailable; retry the same operation'),503
        handle._access_policy='authenticated-service'
        handle._authorizes_before_body=True
        return handle
    return decorate


@ai_assistant_bp.get('/<project_id>/ai-assistant/config')
@assistant_request()
def configuration(runtime,uid,project_id,body):
    result = runtime.ai_assistant.configuration_read(uid,project_id)
    result['cost_approved'] = cost_approved()
    return result


def cost_approval_key():
    """Bind presentation consent to this validated login, never an account setting."""
    token = session.get('auth_session')
    return hashlib.sha256(token.encode('utf8')).hexdigest() if isinstance(token,str) and token else None


def cost_approved():
    key = cost_approval_key()
    return key is not None and session.get('ai_chat_cost_approval') == key


@ai_assistant_bp.get('/<project_id>/ai-assistant/model')
@assistant_request(query=('provider','model'))
def model_input(runtime,uid,project_id,body):
    return runtime.ai_assistant.model_input(uid,project_id,request.args.get('provider'),request.args.get('model',''))


@ai_assistant_bp.get('/<project_id>/ai-assistant/turns')
@assistant_request(query=('limit','offset'))
def turns(runtime,uid,project_id,body):
    values={}
    for key,default in (('limit',10),('offset',0)):
        value=request.args.get(key,str(default))
        if not value.isascii() or not value.isdecimal() or len(value)>6:
            raise EditError('invalid','Pagination requires nonnegative integers')
        values[key]=int(value)
    return runtime.ai_assistant.page(uid,project_id,**values)


@ai_assistant_bp.post('/<project_id>/ai-assistant/turns')
@assistant_request()
def start(runtime,uid,project_id,body):
    result = runtime.ai_assistant.start(uid,project_id,body)
    # Store only after successful admission/replay. The existing service still
    # checks explicit approval on every bounded command and enforces all limits.
    key = cost_approval_key()
    if result.get('success') is True and body.get('confirm_cost') is True and key is not None:
        session['ai_chat_cost_approval'] = key
    return result


@ai_assistant_bp.get('/<project_id>/ai-assistant/turns/<turn_id>')
@assistant_request()
def detail(runtime,uid,project_id,body,turn_id):
    return runtime.ai_assistant.read(uid,project_id,turn_id)


@ai_assistant_bp.get('/<project_id>/ai-assistant/turns/<turn_id>/navigation')
@assistant_request()
def navigation(runtime,uid,project_id,body,turn_id):
    return runtime.ai_assistant.navigation(uid,project_id,turn_id)


@ai_assistant_bp.post('/<project_id>/ai-assistant/turns/<turn_id>/cancel')
@assistant_request()
def cancel(runtime,uid,project_id,body,turn_id):
    return runtime.ai_assistant.cancel(uid,project_id,turn_id,body)


@ai_assistant_bp.post('/<project_id>/ai-assistant/turns/<turn_id>/tags')
@assistant_request()
def tags(runtime,uid,project_id,body,turn_id):
    return runtime.ai_assistant.review(uid,project_id,turn_id,body,kind='tags')


@ai_assistant_bp.post('/<project_id>/ai-assistant/turns/<turn_id>/apply')
@assistant_request()
def apply_changes(runtime,uid,project_id,body,turn_id):
    return runtime.ai_assistant.apply(uid,project_id,turn_id,body,ip=request.remote_addr or '')


@ai_assistant_bp.post('/<project_id>/ai-assistant/turns/<turn_id>/apply-graphics')
@assistant_request()
def apply_graphics(runtime,uid,project_id,body,turn_id):
    return runtime.ai_assistant.apply_graphics(uid,project_id,turn_id,body)


@ai_assistant_bp.post('/<project_id>/ai-assistant/turns/<turn_id>/image-edits/<job_id>/apply')
@assistant_request()
def apply_graphic_image_edit(runtime,uid,project_id,body,turn_id,job_id):
    return runtime.ai_assistant.apply_graphic_image_edit(uid,project_id,turn_id,job_id,body)


@ai_assistant_bp.post('/<project_id>/ai-assistant/history/clear')
@assistant_request()
def clear(runtime,uid,project_id,body):
    return runtime.ai_assistant.clear(uid,project_id,body)
