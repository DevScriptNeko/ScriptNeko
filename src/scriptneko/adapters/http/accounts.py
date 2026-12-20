"""Versioned administrator account API."""

from flask import Blueprint, current_app, jsonify, request, session
from scriptneko.services.accounts import AccountError

accounts_bp = Blueprint("accounts_v1", __name__, url_prefix="/api/v1/users")


def authenticated(function):
    function._access_policy = "authenticated-service"
    return function


def service():
    return current_app.extensions["scriptneko"].accounts


def payload(allowed):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) - set(allowed):
        raise AccountError("invalid", "Expected JSON object with supported fields")
    return data


def account_error(error):
    return jsonify(success=False, code=error.code, error=str(error)), {
        "invalid": 400,
        "unauthenticated": 401,
        "forbidden": 403,
        "not_found": 404,
        "conflict": 409,
    }[error.code]


@accounts_bp.get("")
@authenticated
def list_accounts():
    try:
        limit, offset = (
            int(request.args.get("limit", 100)),
            int(request.args.get("offset", 0)),
        )
    except ValueError as exc:
        raise AccountError("invalid", "Invalid pagination") from exc
    return jsonify(service().list(session.get("user_id"), limit, offset))


@accounts_bp.get("/<int:user_id>")
@authenticated
def get_account(user_id):
    return jsonify(service().get(session.get("user_id"), user_id))


@accounts_bp.post("")
@authenticated
def create_account():
    data = payload({"username", "password", "role"})
    user = service().create(
        session.get("user_id"),
        data.get("username"),
        data.get("password"),
        data.get("role", "translator"),
    )
    return jsonify(user), 201, {"Location": f"/api/v1/users/{user['id']}"}


@accounts_bp.put("/<int:user_id>/password")
@authenticated
def change_password(user_id):
    service().password(
        session.get("user_id"), user_id, payload({"password"}).get("password")
    )
    return jsonify(success=True)


@accounts_bp.put("/<int:user_id>/activation")
@authenticated
def activate_account(user_id):
    return jsonify(
        service().activate(
            session.get("user_id"), user_id, payload({"active"}).get("active")
        )
    )
