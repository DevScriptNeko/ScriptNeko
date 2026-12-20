"""Minimal public readiness and administrator-only support export."""
from flask import Blueprint, current_app, jsonify, request, session
from scriptneko.adapters.diagnostics import report
from .projects import authenticated, project_error

operations_bp = Blueprint('operations_v1', __name__)


@operations_bp.get('/healthz')
def health():
    runtime = current_app.extensions['scriptneko']
    status = report(runtime.paths.root, runtime)
    ready = status['database']['status'] == 'readable' and status['runner']['status'] == 'healthy'
    return jsonify(status='ready' if ready else 'not_ready'), 200 if ready else 503


# Process operations share the operations namespace; public health stays minimal.
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.projects import ProjectError
from scriptneko.services.accounts import AccountError


@operations_bp.before_app_request
def process_body_limit():
    if request.endpoint in {'operations_v1.process', 'operations_v1.restart'}:
        request.max_content_length = 2048


def process_call(mutate=False):
    try:
        if request.args:
            raise ProjectError('invalid', 'Unsupported query')
        service = current_app.extensions['scriptneko'].process_operations
        identity = (session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))
        if mutate:
            return service.restart(*identity, request.get_json(silent=True))
        return service.read(*identity)
    except (ProjectError, AccountError, RequestEntityTooLarge):
        raise
    except Exception:
        current_app.extensions['scriptneko'].error_logger.error('process_operation_unavailable')
        return project_error(ProjectError('unavailable', 'Process operation unavailable; check current process'))


@operations_bp.get('/api/v1/operations/process')
@authenticated
def process():
    return process_call()


@operations_bp.post('/api/v1/operations/restart')
@authenticated
def restart():
    return process_call(True)


@operations_bp.errorhandler(ProjectError)
def process_error(error):
    return project_error(error)


@operations_bp.errorhandler(RequestEntityTooLarge)
def process_too_large(error):
    return project_error(ProjectError('too_large', 'Process command exceeds 2 KiB'))
