"""Authenticated private check jobs; approval presentation lasts one login."""
from functools import wraps
import sqlite3

from flask import Blueprint, current_app, jsonify, request, session
from scriptneko.sdk import PluginError
from scriptneko.services.edits import EditError
from .ai_assistant import cost_approval_key, cost_approved

character_gender_bp = Blueprint('character_gender_v1', __name__, url_prefix='/api/v1/projects')


def private(function):
    @wraps(function)
    def handle(project_id, **kw):
        service = current_app.extensions['scriptneko'].character_gender
        uid = session.get('user_id')
        try:
            service.authorize(uid, project_id)  # Before body decoding or private row lookup.
            if request.args:
                raise EditError('invalid', 'Character checks accept no query fields')
            body = None
            if request.method == 'POST':
                request.max_content_length = 16 * 1024
                body = request.get_json(silent=True) if request.is_json else None
                if type(body) is not dict:
                    raise EditError('invalid', 'A JSON object is required')
            return jsonify(function(service, uid, project_id, body, **kw))
        except EditError as error:
            code = dict(sign_in_required=401, unauthenticated=401, forbidden=403,
                        not_found=404, conflict=409, operation_conflict=409,
                        confirmation=409, busy=409, too_large=413, unavailable=503).get(error.code, 400)
            return jsonify(success=False, code=error.code, error=str(error)), code
        except PluginError:
            return jsonify(success=False, code='input', error='Check the enabled AI provider and model settings'), 400
        except sqlite3.Error:
            return jsonify(success=False, code='unavailable', error='Character-check storage is unavailable'), 503
    handle._access_policy = 'authenticated-service'
    handle._authorizes_before_body = True
    return handle


@character_gender_bp.get('/<project_id>/characters/ai-gender-checks/config')
@private
def config(service, uid, project_id, body):
    return service.settings(uid, project_id) | {'cost_approved': cost_approved()}


@character_gender_bp.post('/<project_id>/characters/ai-gender-checks')
@private
def start(service, uid, project_id, body):
    if cost_approved():
        body = body | {'confirm_cost': True}
    result = service.start(uid, project_id, body)
    if body.get('confirm_cost') is True and cost_approval_key() is not None:
        session['ai_chat_cost_approval'] = cost_approval_key()
    return result


@character_gender_bp.get('/<project_id>/characters/ai-gender-checks/<check_id>')
@private
def read(service, uid, project_id, body, check_id):
    return service.read(uid, project_id, check_id)


@character_gender_bp.post('/<project_id>/characters/ai-gender-checks/<check_id>/cancel')
@private
def cancel(service, uid, project_id, body, check_id):
    if body:
        raise EditError('invalid', 'Cancel accepts an empty object')
    return service.cancel(uid, project_id, check_id)
