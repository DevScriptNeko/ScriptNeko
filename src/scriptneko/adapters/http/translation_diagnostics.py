"""Bounded project/file v1 history and diagnostic maintenance; no disk selectors."""
from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.projects import ProjectError
from scriptneko.services.accounts import AccountError
from .projects import authenticated, project_error

diagnostics_bp = Blueprint('translation_diagnostics_v1', __name__)


@diagnostics_bp.before_app_request
def bounds():
    if request.blueprint == 'translation_diagnostics_v1':
        request.max_content_length = 2048


def call(action, *args):
    try:
        if any(len(request.args.getlist(key)) != 1 for key in request.args):
            raise ProjectError('invalid', 'Duplicate query parameter')
        if action not in {'attempts', 'batches'} and request.args:
            raise ProjectError('invalid', 'Unsupported query')
        service = current_app.extensions['scriptneko'].translation_diagnostics
        return getattr(service, action)(session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'), *args)
    except (ProjectError, AccountError, RequestEntityTooLarge):
        raise
    except Exception:
        return project_error(ProjectError('unavailable', 'Translation diagnostics unavailable'))


@diagnostics_bp.get('/api/v1/projects/<project_id>/translation-attempts')
@authenticated
def attempts(project_id):
    return call('attempts', project_id, request.args.to_dict())


@diagnostics_bp.get('/api/v1/projects/<project_id>/translation-batches')
@authenticated
def batches(project_id):
    return call('batches', project_id, request.args.to_dict())


@diagnostics_bp.get('/api/v1/operations/diagnostic-files')
@authenticated
def read():
    return call('read')


@diagnostics_bp.post('/api/v1/operations/diagnostic-files/clear')
@authenticated
def clear():
    return call('clear', request.get_json(silent=True))


@diagnostics_bp.errorhandler(ProjectError)
def error(error):
    return project_error(error)


@diagnostics_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError('too_large', 'Diagnostic command exceeds 2 KiB'))
