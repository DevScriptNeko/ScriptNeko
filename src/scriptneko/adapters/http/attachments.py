"""Session adapter for entry attachments; filenames never select a server path."""

from flask import Blueprint, request, Response
from scriptneko.services.edits import EditError
from .project_session import project_session

attachments_bp = Blueprint("attachments_v1", __name__, url_prefix="/api/v1/projects")


def query():
    if request.args:
        raise EditError("invalid", "Unsupported attachment query")


@attachments_bp.route(
    "/<project_id>/entries/<int:entry_id>/attachments", methods=["GET", "POST"]
)
@project_session("attachments")
def collection(service, actor, project_id, entry_id):
    query()
    if request.method == "GET":
        return service.list(actor, project_id, entry_id)
    if (
        set(request.files) != {"file"}
        or len(request.files.getlist("file")) != 1
        or set(request.form) != {"operation_id"}
        or len(request.form.getlist("operation_id")) != 1
    ):
        raise EditError("invalid", "Expected one file and operation_id")
    file = request.files["file"]
    return service.upload(
        actor,
        project_id,
        entry_id,
        request.form["operation_id"],
        file.stream,
        file.filename,
    )


@attachments_bp.delete(
    "/<project_id>/entries/<int:entry_id>/attachments/<int:attachment_id>"
)
@project_session("attachments")
def remove(service, actor, project_id, entry_id, attachment_id):
    query()
    return service.delete(
        actor, project_id, entry_id, attachment_id, request.get_json(silent=True)
    )


@attachments_bp.get(
    "/<project_id>/entries/<int:entry_id>/attachments/<int:attachment_id>/content"
)
@project_session("attachments")
def content(service, actor, project_id, entry_id, attachment_id):
    query()
    data, mime = service.read(actor, project_id, entry_id, attachment_id)
    return Response(
        data,
        mimetype=mime,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@attachments_bp.get(
    "/<project_id>/entries/<int:entry_id>/attachments/<int:attachment_id>/thumbnail"
)
@project_session("attachments")
def thumbnail(service, actor, project_id, entry_id, attachment_id):
    query()
    data, mime, digest = service.thumbnail(actor, project_id, entry_id, attachment_id)
    return Response(data, mimetype=mime, headers={
        "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
        "ETag": '"' + digest + '"',
    })
