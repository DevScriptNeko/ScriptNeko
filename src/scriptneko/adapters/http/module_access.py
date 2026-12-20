"""Current administrator authority precedes module-settings command decoding."""

import sqlite3

from flask import Blueprint, current_app, jsonify, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.edits import EditError


module_access_bp = Blueprint('module_access_v1', __name__, url_prefix='/api/v1/settings/module-access')


@module_access_bp.before_app_request
def body_limit():
    if request.blueprint == module_access_bp.name:
        request.max_content_length = 16 * 1024


@module_access_bp.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return jsonify(success=False, code='too_large', error='Module settings request exceeds 16 KiB'), 413


def endpoint(kind):
    def decorate(function):
        def handle(subject):
            service = current_app.extensions['scriptneko'].module_access
            actor = session.get('user_id')
            try:
                # Check before reading arbitrary request bytes, including PATCH.
                current = service.read(actor, kind, subject)
                if request.args:
                    raise EditError('invalid', 'Unsupported module settings query')
                if request.method == 'GET':
                    return jsonify(current)
                body = request.get_json(silent=True) if request.is_json else None
                return jsonify(service.update(actor, kind, subject, body))
            except EditError as error:
                return jsonify(success=False, code=error.code, error=str(error),
                               **({'current': error.current} if error.current is not None else {})), {
                    'forbidden': 403 if actor else 401, 'not_found': 404,
                    'conflict': 409, 'operation_conflict': 409, 'unavailable': 503,
                }.get(error.code, 400)
            except sqlite3.Error:
                return jsonify(success=False, code='unavailable', error='Module settings storage is unavailable'), 503
        handle.__name__ = function.__name__
        handle._access_policy = 'authenticated-service'
        handle._authorizes_before_body = True
        return handle
    return decorate


@module_access_bp.route('/accounts/<int:subject>', methods=['GET', 'PATCH'])
@endpoint('account')
def account(subject):
    pass


@module_access_bp.route('/projects/<subject>', methods=['GET', 'PATCH'])
@endpoint('project')
def project(subject):
    pass

