"""Small queue commands; never accepts client-selected SQL or job lists."""

from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge

from scriptneko.services.accounts import AccountError
from scriptneko.services.projects import ProjectError
from .projects import authenticated, project_error

queue_controls_bp = Blueprint('queue_controls_v1', __name__)


@queue_controls_bp.before_app_request
def bounds():
    if request.blueprint == 'queue_controls_v1':
        request.max_content_length = 1024


def call(method, *args):
    try:
        if request.args and (method != 'read' or set(request.args) != {'project_id'} or len(request.args.getlist('project_id')) != 1):
            raise ProjectError('invalid', 'Queue commands accept no query parameters')
        runtime = current_app.extensions['scriptneko']
        service = runtime.queue_starts if method in {'run','preview'} else runtime.queue_controls
        return getattr(service, method)(
            session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'), *args)
    except ProjectError, AccountError, RequestEntityTooLarge:
        raise
    except Exception:
        return project_error(ProjectError('unavailable', 'Queue command unavailable; retry the same command'))


@queue_controls_bp.get('/api/v1/job-queue/pause-scope')
@authenticated
def read():
    return call('read', request.args.to_dict())


@queue_controls_bp.post('/api/v1/job-queue/pause')
@authenticated
def pause():
    return call('pause', request.get_json(silent=True))


@queue_controls_bp.post('/api/v1/job-queue/start')
@authenticated
def start():
    return call('run', request.get_json(silent=True))


@queue_controls_bp.post('/api/v1/job-queue/preview')
@authenticated
def preview():
    return call('preview', request.get_json(silent=True))


@queue_controls_bp.errorhandler(ProjectError)
def error(error):
    return project_error(error)


@queue_controls_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError('too_large', 'Queue command exceeds 1 KiB'))
