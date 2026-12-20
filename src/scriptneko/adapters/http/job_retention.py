"""Retention transport: explicit read and receipt-backed compaction command."""

from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.accounts import AccountError
from scriptneko.services.projects import ProjectError
from .projects import authenticated, project_error

job_retention_bp = Blueprint('job_retention_v1',__name__)


@job_retention_bp.before_app_request
def bounds():
    if request.blueprint == 'job_retention_v1': request.max_content_length = 2048


def call(method, data):
    try:
        if any(len(request.args.getlist(key)) != 1 for key in request.args) or (method=='apply' and request.args):
            raise ProjectError('invalid','Unsupported query')
        return getattr(current_app.extensions['scriptneko'].job_retention,method)(
            session.get('user_id'),session.get('auth_stamp'),session.get('auth_session'),data)
    except (ProjectError,AccountError,RequestEntityTooLarge):
        raise
    except Exception:
        return project_error(ProjectError('unavailable','Retention unavailable; retry only the same command'))


@job_retention_bp.get('/api/v1/jobs/retention-scope')
@authenticated
def read():
    return call('read',request.args.to_dict())


@job_retention_bp.post('/api/v1/jobs/retention')
@authenticated
def apply():
    return call('apply',request.get_json(silent=True))


@job_retention_bp.errorhandler(ProjectError)
def error(error):
    return project_error(error)


@job_retention_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError('too_large','Retention command exceeds 2 KiB'))
