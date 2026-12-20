"""Account preferences for browsers; machine dictionary operations require loopback."""
from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.accounts import AccountError
from scriptneko.services.projects import ProjectError
from .projects import authenticated, project_error

spelling_settings_bp = Blueprint('spelling_settings_v1', __name__, url_prefix='/api/v1/settings/spelling')


@spelling_settings_bp.before_app_request
def bound_body():
    if request.blueprint == spelling_settings_bp.name:
        request.max_content_length = 8192


def identity():
    return session.get('user_id'), session.get('auth_stamp'), session.get('auth_session')


def runtime():
    result = current_app.extensions['scriptneko']
    if result.closing.is_set():
        raise ProjectError('unavailable', 'Server is stopping')
    if request.args:
        raise ProjectError('invalid', 'Unsupported query')
    return result


@spelling_settings_bp.route('', methods=['GET', 'PATCH'])
@authenticated
def preferences():
    try:
        host = runtime()
        if request.method == 'GET':
            return host.spelling_settings.read(*identity(), local=host.direct_loopback())
        return host.spelling_settings.update(identity(), request.get_json(silent=True), local=host.direct_loopback())
    except (ProjectError, AccountError, RequestEntityTooLarge):
        raise
    except Exception:
        current_app.extensions['scriptneko'].error_logger.error('spelling_settings_unavailable')
        return project_error(ProjectError('unavailable', 'Spelling settings unavailable; retry the same command'))


@spelling_settings_bp.post('/dictionaries/download')
@authenticated
def download():
    try:
        host = runtime()
        if request.get_json(silent=True) != {}:
            raise ProjectError('invalid', 'Expected an empty JSON object')
        return host.spelling_settings.download_dictionaries(identity(), local=host.direct_loopback())
    except (ProjectError, AccountError, RequestEntityTooLarge):
        raise
    except Exception:
        current_app.extensions['scriptneko'].error_logger.error('spelling_dictionary_unavailable')
        return project_error(ProjectError('unavailable', 'Windows language settings unavailable'))


@spelling_settings_bp.errorhandler(ProjectError)
def controlled(error):
    return project_error(error)


@spelling_settings_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError('too_large', 'Spelling settings request exceeds 8 KiB'))
