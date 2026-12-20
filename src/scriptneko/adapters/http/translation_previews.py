"""Project draft previews, bounded body and current session credentials."""

from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.projects import ProjectError
from scriptneko.services.accounts import AccountError
from .projects import authenticated, project_error

translation_previews_bp = Blueprint("translation_previews_v1", __name__)


@translation_previews_bp.before_app_request
def preview_limit():
    if request.blueprint == "translation_previews_v1":
        request.max_content_length = 4 * 1024 * 1024


@translation_previews_bp.post("/api/v1/projects/<project_id>/translation-previews")
@authenticated
def preview(project_id):
    try:
        if request.args:
            raise ProjectError("invalid", "Query parameters are not supported")
        return current_app.extensions["scriptneko"].translation_previews.preview(
            session.get("user_id"),
            session.get("auth_stamp"),
            session.get("auth_session"),
            project_id,
            request.get_json(silent=True),
        )
    except ProjectError, AccountError, RequestEntityTooLarge:
        raise
    except Exception:
        return project_error(
            ProjectError(
                "unavailable",
                "Preview unavailable; another attempt may incur another charge",
            )
        )


@translation_previews_bp.errorhandler(ProjectError)
def error(error):
    return project_error(error)


@translation_previews_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError("too_large", "Preview exceeds 4 MiB"))
