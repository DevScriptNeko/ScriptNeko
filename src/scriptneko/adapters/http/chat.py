"""Session transport for project chat and the account-wide unread badge."""

import sqlite3
from flask import Blueprint, current_app, request, session
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.projects import ProjectError
from .projects import authenticated
from .project_session import project_session

chat_bp = Blueprint("chat_v1", __name__, url_prefix="/api/v1/projects")
chat_account_bp = Blueprint("chat_account_v1", __name__, url_prefix="/api/v1/chat")
authorized = project_session("chat")


def payload():
    if request.args:
        raise EditError("invalid", "Query parameters are not supported")
    return request.get_json(silent=True)


def kind(value):
    if value not in {"users", "groups"}:
        raise EditError("not_found", "Conversation type not found")
    return "user" if value == "users" else "group"


@chat_account_bp.get("/unread")
@authenticated
def unread():
    try:
        payload()
        return current_app.extensions["scriptneko"].chat.unread(
            Actor(session.get("user_id"))
        )
    except EditError as error:
        raise ProjectError(
            "forbidden" if error.code == "sign_in_required" else error.code, str(error)
        ) from error
    except sqlite3.Error as error:
        raise ProjectError("unavailable", "Chat database unavailable") from error


@chat_bp.get("/<project_id>/chat/contacts")
@authorized
def contacts(service, actor, project_id):
    payload()
    return service.contacts(actor, project_id)


@chat_bp.route("/<project_id>/chat/groups", methods=["GET", "POST"])
@authorized
def groups(service, actor, project_id):
    body = payload()
    return (
        service.groups(actor, project_id)
        if request.method == "GET"
        else service.mutate(actor, project_id, "create", body)
    )


@chat_bp.route("/<project_id>/chat/groups/<int:group_id>", methods=["PATCH", "DELETE"])
@authorized
def group(service, actor, project_id, group_id):
    return service.mutate(
        actor,
        project_id,
        "update" if request.method == "PATCH" else "delete",
        payload(),
        group_id,
    )


@chat_bp.route(
    "/<project_id>/chat/<conversation_kind>/<int:target>/messages",
    methods=["GET", "POST"],
)
@authorized
def messages(service, actor, project_id, conversation_kind, target):
    selected = kind(conversation_kind)
    if request.method == "POST":
        return service.mutate(actor, project_id, "send", payload(), target, selected)
    if set(request.args) - {"before_id", "limit"} or any(
        len(values) != 1 for _, values in request.args.lists()
    ):
        raise EditError("invalid", "Unsupported pagination")
    args = {
        key: request.args.get(key, default)
        for key, default in [("before_id", "0"), ("limit", "100")]
    }
    if any(
        not value.isascii() or not value.isdigit() or len(value) > 16
        for value in args.values()
    ):
        raise EditError("invalid", "Integer pagination required")
    return service.thread(
        actor, project_id, selected, target, int(args["before_id"]), int(args["limit"])
    )


@chat_bp.put("/<project_id>/chat/<conversation_kind>/<int:target>/read-state")
@authorized
def mark(service, actor, project_id, conversation_kind, target):
    return service.mark(actor, project_id, kind(conversation_kind), target, payload())
