"""Transport only: job reads are authorized and assembled by JobQueries."""

from flask import Blueprint, current_app, request, session
from scriptneko.services.accounts import AccountError
from scriptneko.services.projects import ProjectError
from .projects import authenticated, project_error

job_queries_bp = Blueprint('job_queries_v1', __name__)


def call(method, *args):
    try:
        if any(len(request.args.getlist(key)) != 1 for key in request.args):
            raise ProjectError('invalid', 'Duplicate query parameters')
        return getattr(current_app.extensions['scriptneko'].job_queries, method)(
            session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'),
            *args, request.args.to_dict())
    except (AccountError, ProjectError):
        raise
    except Exception:
        return project_error(ProjectError('unavailable', 'Job read unavailable'))


@job_queries_bp.get('/api/v1/jobs')
@authenticated
def list_jobs():
    return call('list')


@job_queries_bp.get('/api/v1/jobs/<identity>')
@authenticated
def detail(identity):
    return call('detail', identity)


@job_queries_bp.get('/api/v1/jobs/<identity>/attempts/<attempt_id>')
@authenticated
def exchange(identity, attempt_id):
    return call('exchange', identity, attempt_id)


@job_queries_bp.get('/api/v1/jobs/<identity>/batches/<batch_id>')
@authenticated
def batch(identity, batch_id):
    return call('batch', identity, batch_id)


@job_queries_bp.errorhandler(ProjectError)
def error(error):
    return project_error(error)
