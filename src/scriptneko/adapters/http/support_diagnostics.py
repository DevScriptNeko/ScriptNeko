"""Administrator authorization before parsing optional diagnostic commands."""
from functools import wraps
from io import BytesIO
import sqlite3
from flask import Blueprint, current_app, request, session, send_file
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.projects import ProjectError
from .projects import project_error

support_diagnostics_bp = Blueprint('support_diagnostics_v1', __name__, url_prefix='/api/v1/operations/support')
MAX_BODY = 16384


def install_limits(app):
    @app.before_request
    def bounds():
        if request.blueprint == support_diagnostics_bp.name:
            request.max_content_length = MAX_BODY


def support_request(function):
    @wraps(function)
    def handle(**kwargs):
        service = current_app.extensions['scriptneko'].support_diagnostics
        identity = (session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))
        service.authorize(*identity)
        if request.args:
            raise ProjectError('invalid', 'Unsupported diagnostic query')
        if request.method == 'POST':
            if (request.content_length or 0) >= MAX_BODY or len(request.get_data(cache=True)) >= MAX_BODY:
                raise ProjectError('too_large', 'Diagnostic request exceeded its boundary')
            body = request.get_json(silent=True) if request.is_json else None
            return function(service, identity, body=body, **kwargs)
        return function(service, identity, **kwargs)
    handle._access_policy = 'authenticated-service'
    handle._authorizes_before_body = True
    return handle


@support_diagnostics_bp.get('')
@support_request
def options(service, identity):
    return service.options(*identity)


@support_diagnostics_bp.post('/reports')
@support_request
def create(service, identity, body):
    return service.create(*identity, body), 202


@support_diagnostics_bp.get('/reports/<report_id>')
@support_request
def read(service, identity, report_id):
    return service.read(*identity, report_id)


@support_diagnostics_bp.get('/reports/<report_id>/download')
@support_request
def download(service, identity, report_id):
    return send_file(BytesIO(service.bundle(*identity, report_id)), mimetype='application/zip',
        as_attachment=True, download_name='scriptneko-support-report.zip', max_age=0)


@support_diagnostics_bp.errorhandler(ProjectError)
def controlled(error):
    statuses = {'busy': 429, 'confirmation': 409, 'state': 409, 'expired': 410, 'operation_conflict': 409}
    if error.code in statuses:
        return {'success': False, 'code': error.code, 'error': str(error)}, statuses[error.code]
    return project_error(error)


@support_diagnostics_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError('too_large', 'Diagnostic request exceeded its boundary'))


@support_diagnostics_bp.errorhandler(sqlite3.Error)
def unavailable(error):
    return project_error(ProjectError('unavailable', 'Diagnostic storage unavailable; retry the same operation'))
