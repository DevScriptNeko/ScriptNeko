"""GlobalSettings/v1: administrator-only public configuration."""
from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.accounts import AccountError
from scriptneko.services.projects import ProjectError
from .projects import authenticated, project_error

global_settings_bp = Blueprint('global_settings_v1', __name__, url_prefix='/api/v1/settings/global')


@global_settings_bp.before_app_request
def bound_body():
    if request.blueprint == global_settings_bp.name:
        request.max_content_length = 2 * 1024 * 1024


@global_settings_bp.route('', methods=['GET', 'PATCH'])
@authenticated
def settings():
    try:
        if request.args:
            raise ProjectError('invalid', 'Unsupported query')
        service = current_app.extensions['scriptneko'].global_settings
        identity = (session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))
        if request.method == 'GET':
            return service.read(*identity)
        runtime = current_app.extensions['scriptneko']
        previous_epoch = runtime.config.get('MCP_EPOCH')
        result = service.update(*identity, request.get_json(silent=True))
        # Retire the old SDK generation only after the writer transaction has
        # ended. Its readers may themselves need that same database boundary.
        if runtime.config.get('MCP_EPOCH') != previous_epoch:
            runtime.mcp_server.invalidate()
        if runtime.config.get('AI_CHAT_ENABLED') is False:
            runtime.ai_assistant.disable()
        return result
    except (ProjectError, AccountError, RequestEntityTooLarge):
        raise
    except Exception:
        current_app.extensions['scriptneko'].error_logger.error('global_settings_unavailable')
        return project_error(ProjectError('unavailable', 'Settings unavailable; retry the same command'))


@global_settings_bp.get('/ai-chat/providers')
@authenticated
def assistant_providers():
    """Administrator-only public capability lookup; never invokes inference."""
    if request.args:
        raise ProjectError('invalid', 'Unsupported query')
    runtime = current_app.extensions['scriptneko']
    runtime.global_settings.read(session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))
    return dict(success=True, providers=runtime.ai_assistant_provider.describe())


@global_settings_bp.errorhandler(ProjectError)
def controlled(error):
    return project_error(error)


@global_settings_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError('too_large', 'Settings request exceeds 2 MiB'))
