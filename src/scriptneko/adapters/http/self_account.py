"""Own account API; current cookie identity is the only target selector."""

from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.accounts import AccountError
from .accounts import account_error
from .projects import authenticated

self_account_bp = Blueprint("self_account_v1", __name__, url_prefix="/api/v1/account")


@self_account_bp.before_app_request
def bound_body():
    if request.blueprint == self_account_bp.name:
        request.max_content_length = 16 * 1024


def service():
    return current_app.extensions["scriptneko"].self_account


@self_account_bp.get("")
@authenticated
def read():
    if request.args:
        raise AccountError("invalid", "Unsupported query")
    try:
        return service().read(session.get("user_id"), session.get("auth_stamp"), session.get("auth_session"))
    except AccountError:
        raise
    except Exception:
        return dict(success=False, code="unavailable", error="Account unavailable"), 503


@self_account_bp.post("/password")
@authenticated
def password():
    if request.args:
        raise AccountError("invalid", "Unsupported query")
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {"current_password", "new_password"}:
        raise AccountError("invalid", "Expected current_password and new_password")
    try:
        return service().password(
            session.get("user_id"), session.get("auth_stamp"), session.get("auth_session"), **data
        )
    except AccountError:
        raise
    except Exception:
        # Includes a potentially lost commit acknowledgement. Never print secrets
        # from a provider exception or automatically retry a password operation.
        current_app.extensions["scriptneko"].error_logger.error(
            "self_password_unavailable"
        )
        return dict(
            success=False,
            code="unavailable",
            error="Password change unavailable; check your session before retrying",
        ), 503


@self_account_bp.errorhandler(AccountError)
def controlled(error):
    return account_error(error)


@self_account_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return dict(
        success=False, code="too_large", error="Account request exceeds 16 KiB"
    ), 413
