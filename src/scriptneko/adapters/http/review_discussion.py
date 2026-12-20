"""Versioned review routes; service owns membership and document/entry scope."""

from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

review_discussion_bp = Blueprint(
    "review_discussion_v1", __name__, url_prefix="/api/v1/projects"
)
authorized = project_session("review_discussion")
entry_path = "/<project_id>/documents/<document_id>/entries/<int:entry_id>/review"


def no_query():
    if request.args:
        raise EditError("invalid", "Unsupported query")


@review_discussion_bp.route(entry_path + "/comments", methods=["GET", "POST"])
@authorized
def comments(service, actor, project_id, document_id, entry_id):
    if request.method == "GET":
        if any(len(request.args.getlist(key)) != 1 for key in request.args):
            raise EditError("invalid", "Repeated comment query fields")
        return service.comments(
            actor, project_id, document_id, entry_id, query=dict(request.args)
        )
    no_query()
    return service.add(
        actor, project_id, document_id, entry_id, request.get_json(silent=True)
    )


@review_discussion_bp.delete(entry_path + "/comments/<int:comment_id>")
@authorized
def delete(service, actor, project_id, document_id, entry_id, comment_id):
    no_query()
    if request.get_data():
        raise EditError("invalid", "DELETE does not accept a body")
    return service.delete(actor, project_id, document_id, entry_id, comment_id)


@review_discussion_bp.get(entry_path + "/history")
@authorized
def history(service, actor, project_id, document_id, entry_id):
    no_query()
    return service.history(actor, project_id, document_id, entry_id)
