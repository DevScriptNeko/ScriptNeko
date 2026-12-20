"""Current project authority is checked before accepting any tag command body."""
from functools import wraps
import sqlite3

from flask import Blueprint, current_app, jsonify, request, session
from scriptneko.services.edits import EditError

dialogue_tags_bp = Blueprint('dialogue_tags_v1', __name__, url_prefix='/api/v1/projects')
MAX_BODY = 16384
STATUS = {'invalid': 400, 'sign_in_required': 401, 'forbidden': 403, 'not_found': 404,
          'conflict': 409, 'operation_conflict': 409, 'too_large': 413, 'locked': 423}


def install_limits(app):
    @app.before_request
    def limits():
        if request.blueprint == 'dialogue_tags_v1':
            request.max_content_length = MAX_BODY


def tags_request(*, write=False, query=()):
    def decorate(function):
        @wraps(function)
        def handle(project_id, **identities):
            service = current_app.extensions['scriptneko'].dialogue_tags
            uid = session.get('user_id')
            try:
                service.authorize(uid, project_id, write=write)
                if (set(request.args) - set(query) or
                        any(len(request.args.getlist(key)) != 1 for key in request.args)):
                    raise EditError('invalid', 'Unsupported dialogue tag query parameters')
                body = None
                if write:
                    if len(request.get_data(cache=True)) >= MAX_BODY:
                        raise EditError('too_large', 'Dialogue tag command is too large')
                    body = request.get_json(silent=True) if request.is_json else None
                    if type(body) is not dict:
                        raise EditError('invalid', 'A JSON object is required')
                return jsonify(function(service, uid, project_id, body, **identities))
            except EditError as error:
                return jsonify(success=False, code=error.code, error=str(error)), STATUS.get(error.code, 400)
            except sqlite3.Error:
                return jsonify(success=False, code='unavailable',
                    error='Tag storage is unavailable; retry the same operation'), 503
        handle._access_policy = 'authenticated-service'
        handle._authorizes_before_body = True
        return handle
    return decorate


def pagination(default=100):
    result = {'q': request.args.get('q', '')}
    for key, fallback in (('limit', default), ('offset', 0)):
        raw = request.args.get(key, str(fallback))
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 9:
            raise EditError('invalid', 'Pagination requires nonnegative integers')
        result[key] = int(raw)
    return result


@dialogue_tags_bp.get('/<project_id>/dialogue-tags')
@tags_request(query=('q', 'limit', 'offset'))
def catalog(service, uid, project_id, body):
    return service.catalog(uid, project_id, **pagination())


@dialogue_tags_bp.post('/<project_id>/dialogue-tags')
@tags_request(write=True)
def create(service, uid, project_id, body):
    return service.create(uid, project_id, body)


@dialogue_tags_bp.patch('/<project_id>/dialogue-tags/<tag_id>')
@tags_request(write=True)
def update(service, uid, project_id, body, tag_id):
    return service.update(uid, project_id, tag_id, body)


@dialogue_tags_bp.get('/<project_id>/documents/<document_id>/entries/<int:entry_id>/tags')
@tags_request()
def read(service, uid, project_id, body, document_id, entry_id):
    return service.read(uid, project_id, document_id, entry_id)


@dialogue_tags_bp.put('/<project_id>/documents/<document_id>/entries/<int:entry_id>/tags')
@tags_request(write=True)
def assign(service, uid, project_id, body, document_id, entry_id):
    return service.assign(uid, project_id, document_id, entry_id, body)


@dialogue_tags_bp.get('/<project_id>/dialogue-tags/<tag_id>/entries')
@tags_request(query=('q', 'limit', 'offset'))
def entries(service, uid, project_id, body, tag_id):
    return service.entries(uid, project_id, tag_id, **pagination(50))
