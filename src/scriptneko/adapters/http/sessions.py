"""Session commands and the login view; all browser writes use Sessions/v1."""

import secrets
from flask import Blueprint, current_app, request, session, render_template, redirect
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.accounts import AccountError
from .accounts import account_error

sessions_bp = Blueprint("sessions_v1", __name__)


def runtime():
    return current_app.extensions["scriptneko"]


def safe_next(raw):
    return (
        raw
        if isinstance(raw, str)
        and len(raw) <= 2048
        and raw.startswith("/")
        and not raw.startswith("//")
        and "\\" not in raw
        and not any(ord(c) < 32 for c in raw)
        else None
    )


@sessions_bp.before_app_request
def bound_body():
    if request.blueprint == sessions_bp.name:
        request.max_content_length = 32 * 1024


@sessions_bp.get("/login")
def login_page():
    target = safe_next(request.args.get("next"))
    if session.get("user_id"):
        return redirect(
            target or ("/" if session.get("user_role") == "admin" else "/my-projects")
        )
    # A deliberate visit creates a fresh form; failed POST never replays secrets.
    session["csrf_token"] = secrets.token_urlsafe(32)
    return render_template(
        "login.html",
        next=target,
        auth_challenge_html=runtime().plugins.challenge_html(),
    )


@sessions_bp.get("/api/v1/session")
def read():
    if request.args:
        raise AccountError("invalid", "Unsupported query")
    return dict(
        authenticated=bool(session.get("user_id")),
        user={
            "id": session["user_id"],
            "username": session["username"],
            "role": session["user_role"],
        }
        if session.get("user_id")
        else None,
    )


@sessions_bp.post("/api/v1/session/login")
def login():
    if request.args:
        raise AccountError("invalid", "Unsupported query")
    if session.get("user_id"):
        raise AccountError("conflict", "Already signed in; reload to continue")
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) - {
        "username",
        "password",
        "challenges",
        "next",
    }:
        raise AccountError("invalid", "Expected supported login fields")
    target = safe_next(data.get("next"))
    try:
        credentials = runtime().sessions.login(
            {k: v for k, v in data.items() if k != "next"},
            session.get("csrf_token"),
            request.remote_addr or "UNKNOWN",
        )
    except AccountError:
        raise
    except Exception:
        runtime().error_logger.error("session_login_unavailable")
        return dict(
            success=False,
            code="unavailable",
            error="Login unavailable; check your session before trying again",
        ), 503
    session.clear()
    session.update(credentials)
    session["csrf_token"] = secrets.token_urlsafe(32)
    session.permanent = True
    return dict(
        success=True,
        redirect=target
        or ("/" if credentials["user_role"] == "admin" else "/my-projects"),
    )


@sessions_bp.post("/api/v1/session/logout")
def logout():
    if request.args or request.get_json(silent=True) != {}:
        raise AccountError("invalid", "Expected empty JSON object")
    try:
        runtime().sessions.logout(session.get("auth_session"))
    except Exception:
        runtime().error_logger.error("session_logout_unavailable")
        return dict(
            success=False,
            code="unavailable",
            error="Logout unavailable; retry to confirm revocation",
        ), 503
    # Do not overwrite a cookie from a newer login. The registry rejects this one.
    return dict(success=True, redirect="/login")


@sessions_bp.errorhandler(AccountError)
def controlled(error):
    return account_error(error)


@sessions_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return dict(
        success=False, code="too_large", error="Session request exceeds 32 KiB"
    ), 413
