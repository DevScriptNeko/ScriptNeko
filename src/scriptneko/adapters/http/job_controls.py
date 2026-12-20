"""Strict job command transport; services own control and atomic submission."""

from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.projects import ProjectError
from scriptneko.services.accounts import AccountError
from scriptneko.services.jobs import JobError
from .projects import authenticated, project_error

job_controls_bp = Blueprint("job_controls_v1", __name__)


@job_controls_bp.before_app_request
def bounds():
    if request.blueprint == "job_controls_v1":
        request.max_content_length = 2048


def call(method, *args):
    try:
        if any(len(request.args.getlist(key)) != 1 for key in request.args) or (
            method in {"control", "submit"} and request.args
        ):
            raise ProjectError("invalid", "Unsupported query")
        runtime = current_app.extensions["scriptneko"]
        service = runtime.job_submissions if method == "submit" else runtime.job_controls
        return getattr(service, method)(
            session.get("user_id"),
            session.get("auth_stamp"),
            session.get("auth_session"),
            *args,
        )
    except ProjectError, AccountError, JobError, RequestEntityTooLarge:
        raise
    except Exception:
        return project_error(
            ProjectError(
                "unavailable", "Job command unavailable; retry only the same command"
            )
        )


@job_controls_bp.get("/api/v1/projects/<project_id>/translation-job")
@authenticated
def read(project_id):
    return call("read", project_id, request.args.to_dict())


@job_controls_bp.post("/api/v1/jobs/<identity>/<action>")
@authenticated
def control(identity, action):
    return call("control", identity, action, request.get_json(silent=True))


@job_controls_bp.post("/api/v1/projects/<project_id>/translation-jobs")
@authenticated
def submit(project_id):
    return call("submit", project_id, request.get_json(silent=True))


@job_controls_bp.errorhandler(ProjectError)
def error(error):
    return project_error(error)


@job_controls_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError("too_large", "Job command exceeds 2 KiB"))
