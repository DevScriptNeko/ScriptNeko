"""Versioned browser task API; rules and current project authority live in the service."""

from io import BytesIO
import json
from flask import Blueprint, request, send_file
from .project_session import project_session
from scriptneko.services.edits import EditError
from werkzeug.exceptions import RequestEntityTooLarge

tasks_bp = Blueprint("tasks_v1", __name__, url_prefix="/api/v1/projects")
authorized = project_session("tasks")


def post_command():
    if request.mimetype != 'multipart/form-data':
        return request.get_json(silent=True), ()
    if set(request.form) != {'command'} or len(request.form.getlist('command')) != 1 or set(request.files) - {'files'}:
        raise EditError('invalid', 'Expected command JSON and optional files')
    raw = request.form['command']
    if len(raw.encode('utf-8')) > 512 * 1024:
        raise EditError('too_large', 'Task command exceeds 512 KiB')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Repeated command fields')
            result[key] = value
        return result
    def invalid_constant(value):
        raise ValueError(value)
    try:
        command = json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant)
    except (ValueError, RecursionError):
        raise EditError('invalid', 'Valid command JSON required') from None
    files = tuple((file.stream, file.filename) for file in request.files.getlist('files'))
    return command, files


@tasks_bp.route("/<project_id>/tasks", methods=["GET", "POST"])
@authorized
def collection(service, actor, project_id):
    if request.method == "GET":
        if any(len(request.args.getlist(key)) != 1 for key in request.args):
            raise EditError("invalid", "Repeated task query fields")
        return service.read(actor, project_id, query=dict(request.args))
    no_attachment_query()
    command, files = post_command()
    return service.mutate(actor, project_id, "create", command, files=files)


@tasks_bp.before_app_request
def bound_read_state():
    # Runs before the host security middleware, which may parse JSON.
    if request.endpoint == "tasks_v1.read_state":
        request.max_content_length = 32768
    elif request.endpoint == "tasks_v1.attachments" and request.method == "POST":
        request.max_content_length = 8 * 1024 * 1024 + 65536
    elif request.endpoint in {"tasks_v1.poll", "tasks_v1.poll_vote"}:
        request.max_content_length = 4096
    elif ((request.endpoint in {'tasks_v1.collection', 'tasks_v1.comments'} and request.method == 'POST')
          or (request.endpoint == 'tasks_v1.item' and request.method == 'PATCH')):
        request.max_content_length = 32 * 1024 * 1024 + 576 * 1024 if request.mimetype == 'multipart/form-data' else 512 * 1024
        request.max_form_memory_size = 512 * 1024
        request.max_form_parts = 21
    elif request.endpoint in {'tasks_v1.reactions', 'tasks_v1.comment_reactions'}:
        request.max_content_length = 4096


@tasks_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return {
        "success": False,
        "code": "too_large",
        "error": "Task request exceeds limit",
    }, 413


@tasks_bp.put("/<project_id>/tasks/read-state")
@authorized
def read_state(service, actor, project_id):
    if request.args:
        raise EditError("invalid", "Read state does not accept query fields")
    return service.mark_read(actor, project_id, request.get_json(silent=True))


@tasks_bp.route("/<project_id>/tasks/<int:task_id>", methods=["GET", "PATCH", "DELETE"])
@authorized
def item(service, actor, project_id, task_id):
    if request.method == "GET":
        return service.read(actor, project_id, task_id)
    if request.method == 'PATCH':
        no_attachment_query()
        command, files = post_command()
        return service.mutate(actor, project_id, 'update', command, task_id, files=files)
    return service.mutate(
        actor,
        project_id,
        "delete",
        request.get_json(silent=True),
        task_id,
    )


@tasks_bp.route("/<project_id>/tasks/<int:task_id>/comments", methods=["GET", "POST"])
@authorized
def comments(service, actor, project_id, task_id):
    if request.method == "GET":
        if any(len(request.args.getlist(key)) != 1 for key in request.args):
            raise EditError("invalid", "Repeated reply query fields")
        return service.read(
            actor, project_id, task_id, comments=True, query=dict(request.args)
        )
    no_attachment_query()
    command, files = post_command()
    return service.mutate(actor, project_id, 'reply', command, task_id, files=files)


@tasks_bp.get("/<project_id>/tasks/<int:task_id>/activity")
@authorized
def activity(service, actor, project_id, task_id):
    if any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise EditError("invalid", "Repeated activity query fields")
    return service.read(actor, project_id, task_id, activity=True, query=dict(request.args))


@tasks_bp.patch("/<project_id>/tasks/<int:task_id>/poll")
@authorized
def poll(service, actor, project_id, task_id):
    if request.args:
        raise EditError('invalid', 'Poll commands do not accept query fields')
    return service.poll_command(actor, project_id, task_id, 'close', request.get_json(silent=True))


@tasks_bp.put("/<project_id>/tasks/<int:task_id>/poll/vote")
@authorized
def poll_vote(service, actor, project_id, task_id):
    if request.args:
        raise EditError('invalid', 'Poll commands do not accept query fields')
    return service.poll_command(actor, project_id, task_id, 'vote', request.get_json(silent=True))


def no_attachment_query():
    if request.args:
        raise EditError("invalid", "Task attachments do not accept query fields")


@tasks_bp.route("/<project_id>/tasks/<int:task_id>/attachments", methods=["GET", "POST"])
@authorized
def attachments(service, actor, project_id, task_id):
    no_attachment_query()
    if request.method == "GET":
        return service.list_attachments(actor, project_id, task_id)
    if (set(request.files) != {"file"} or len(request.files.getlist("file")) != 1
            or set(request.form) - {"operation_id", 'comment_id'} or len(request.form.getlist("operation_id")) != 1
            or ('comment_id' in request.form and len(request.form.getlist('comment_id')) != 1)):
        raise EditError("invalid", "Expected one file, operation_id and optional comment_id")
    comment_id = request.form.get('comment_id')
    if comment_id is not None:
        if not comment_id.isascii() or not comment_id.isdecimal() or len(comment_id) > 19:
            raise EditError('invalid', 'Positive comment_id required')
        comment_id = int(comment_id)
    file = request.files["file"]
    return service.upload_attachment(actor, project_id, task_id, request.form["operation_id"], file.stream, file.filename,
                                     comment_id=comment_id)


@tasks_bp.delete("/<project_id>/tasks/<int:task_id>/attachments/<int:attachment_id>")
@authorized
def delete_attachment(service, actor, project_id, task_id, attachment_id):
    no_attachment_query()
    return service.delete_attachment(actor, project_id, task_id, attachment_id, request.get_json(silent=True))


@tasks_bp.get("/<project_id>/tasks/<int:task_id>/attachments/<int:attachment_id>/content")
@authorized
def attachment_content(service, actor, project_id, task_id, attachment_id):
    no_attachment_query()
    data, filename = service.read_attachment(actor, project_id, task_id, attachment_id)
    response = send_file(BytesIO(data), mimetype="application/octet-stream", as_attachment=True,
                         download_name=filename, conditional=False, max_age=0)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "sandbox"
    return response


@tasks_bp.get('/<project_id>/tasks/<int:task_id>/attachments/archive')
@authorized
def attachment_archive(service, actor, project_id, task_id):
    no_attachment_query()
    archive, filename = service.read_attachment_archive(actor, project_id, task_id)
    try:
        size = archive.seek(0, 2)
        archive.seek(0)
        response = send_file(archive, mimetype='application/zip', as_attachment=True,
                             download_name=filename, conditional=False, etag=False, max_age=0)
        response.content_length = size
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Content-Security-Policy'] = 'sandbox'
        response.call_on_close(archive.close)
        return response
    except BaseException:
        archive.close()
        raise


def inline_image(service, actor, project_id, task_id, attachment_id, *, thumbnail):
    no_attachment_query()
    data, mime, filename = service.read_attachment_image(actor, project_id, task_id, attachment_id, thumbnail=thumbnail)
    response = send_file(BytesIO(data), mimetype=mime, as_attachment=False,
                         download_name=filename, conditional=False, max_age=0)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = "default-src 'none'; sandbox"
    return response


@tasks_bp.get('/<project_id>/tasks/<int:task_id>/attachments/<int:attachment_id>/thumbnail')
@authorized
def attachment_thumbnail(service, actor, project_id, task_id, attachment_id):
    return inline_image(service, actor, project_id, task_id, attachment_id, thumbnail=True)


@tasks_bp.get('/<project_id>/tasks/<int:task_id>/attachments/<int:attachment_id>/preview')
@authorized
def attachment_preview(service, actor, project_id, task_id, attachment_id):
    return inline_image(service, actor, project_id, task_id, attachment_id, thumbnail=False)


def post_reactions(service, actor, project_id, task_id, comment_id):
    if request.method == 'GET':
        if any(len(request.args.getlist(key)) != 1 for key in request.args):
            raise EditError('invalid', 'Repeated reaction query fields')
        return service.reaction_users(actor, project_id, task_id, comment_id, dict(request.args))
    no_attachment_query()
    return service.reaction_command(actor, project_id, task_id, comment_id, request.get_json(silent=True))


@tasks_bp.route('/<project_id>/tasks/<int:task_id>/reactions', methods=['GET', 'POST'])
@authorized
def reactions(service, actor, project_id, task_id):
    return post_reactions(service, actor, project_id, task_id, None)


@tasks_bp.route('/<project_id>/tasks/<int:task_id>/comments/<int:comment_id>/reactions', methods=['GET', 'POST'])
@authorized
def comment_reactions(service, actor, project_id, task_id, comment_id):
    return post_reactions(service, actor, project_id, task_id, comment_id)
