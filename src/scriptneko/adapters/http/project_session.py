"""Session-to-actor adapter shared by project guest/member browser APIs."""

from functools import wraps
from hashlib import sha256
import sqlite3
import secrets
from flask import current_app, jsonify, request, session, Response
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.guest_entry import guest_grant_key


def project_session(service_name):
    def authorized(function):
        @wraps(function)
        def call(project_id, **kwargs):
            runtime = current_app.extensions["scriptneko"]
            try:
                with runtime.project_work() as work:
                    project = work.projects.get(project_id)
                if not project:
                    raise EditError("not_found", "Project not found")
                if not session.get("csrf_token"):
                    session["csrf_token"] = secrets.token_urlsafe(32)
                actor = Actor(
                    user_id=session.get("user_id"),
                    guest_key=sha256(session["csrf_token"].encode()).hexdigest(),
                    guest_stamp=session.get(guest_grant_key(project.id), ""),
                )
                if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'}:
                    if service_name != 'guest_entry':
                        # Reuse the editor's current project-read policy before
                        # decoding an untrusted command. Resource/action rules
                        # remain in the owning service and are checked again.
                        with runtime.file_catalog.work() as work:
                            work.files.edits.authorize(actor, project_id, 'editor', module=None)
                    if request.is_json and not isinstance(request.get_json(silent=True), dict):
                        raise EditError('invalid', 'Expected a JSON object')
                result = function(
                    getattr(runtime, service_name), actor, project_id, **kwargs
                )
                return result if isinstance(result, Response) else jsonify(result)
            except EditError as error:
                code = {
                    "invalid": 400,
                    "precondition": 428,
                    "locked": 423,
                    "forbidden": 403 if session.get("user_id") else 401,
                    "not_found": 404,
                    "window_pending": 404,
                    "operation_conflict": 409,
                    "conflict": 409,
                    "unavailable": 503,
                    "too_large": 413,
                    "download_forbidden": 403,
                    "sign_in_required": 403,
                    "role_forbidden": 403,
                }.get(error.code, 400)
                return jsonify(success=False, code=error.code, error=str(error),
                               **({'rejected_operation_id': error.rejected_operation_id}
                                  if error.rejected_operation_id else {}),
                               **({'current':error.current} if error.current is not None else {})), code
            except sqlite3.Error:
                return jsonify(
                    success=False,
                    code="unavailable",
                    error="Project database unavailable",
                ), 503

        call._access_policy = "project-service"
        call._authorizes_before_body = True
        return call

    return authorized
