"""Shared device HTTP boundary. A browser session never supplies authority."""
from functools import wraps
import sqlite3

from flask import current_app, jsonify, request
from scriptneko.services.edits import EditError


def device_endpoint(handler):
    @wraps(handler)
    def wrapped(*args, **kwargs):
        try:
            return handler(*args, **kwargs)
        except EditError as error:
            status = {'unauthorized':401, 'forbidden':403, 'role_forbidden':403, 'not_found':404,
                      'conflict':409, 'operation_conflict':409, 'locked':423, 'precondition':428,
                      'unavailable':503}.get(error.code, 400)
            return jsonify(success=False, code=error.code, error=str(error),
                           **({'current':error.current} if error.current is not None else {})), status
        except sqlite3.Error:
            return jsonify(success=False, code='unavailable', error='Project database unavailable'), 503
    wrapped._access_policy = 'local-device'
    return wrapped


def authorize(project_id, *, scope='native'):
    """Resolve only from the catalog and revalidate current credential/ACL."""
    runtime = current_app.extensions['scriptneko']
    if runtime.closing.is_set():
        raise EditError('unavailable', 'Server is stopping')
    if not runtime.direct_loopback():
        raise EditError('forbidden', 'Direct loopback required')
    if request.headers.get('X-ScriptNeko-Device-API') != '2':
        raise EditError('invalid', 'Local Device API 2 header required')
    with runtime.project_work() as work:
        project = work.projects.get(project_id)
    scheme, _, token = request.headers.get('Authorization', '').partition(' ')
    user = runtime.device_credentials.validate(token, project.id, scope) if project and scheme == 'Bearer' and token else None
    if not user:
        raise EditError('unauthorized', 'Local credential missing, expired or revoked; reconnect from editor')
    return project, user


def query(allowed=()):
    if set(request.args) - set(allowed) or any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise EditError('invalid', 'Unsupported or repeated query parameter')
    return request.args.to_dict()
