"""Session/CSRF cover API. Client filenames never select storage or MIME."""
from flask import Blueprint, Response, request
from scriptneko.services.edits import EditError
from .project_session import project_session

project_covers_bp = Blueprint('project_covers_v1', __name__, url_prefix='/api/v1/projects')


@project_covers_bp.route('/<project_id>/cover', methods=['GET', 'PUT', 'DELETE'])
@project_session('project_covers')
def cover(service, actor, project_id):
    if request.args:
        raise EditError('invalid', 'Cover metadata does not accept query fields')
    if request.method == 'GET':
        return service.read(actor, project_id)
    if request.method == 'DELETE':
        return service.remove(actor, project_id, request.get_json(silent=True))
    request.max_content_length = 5 * 1024 * 1024 + 65536  # Image plus bounded multipart envelope.
    if (set(request.form) != {'revision', 'operation_id'} or set(request.files) != {'file'}
            or any(len(request.form.getlist(key)) != 1 for key in request.form)
            or len(request.files.getlist('file')) != 1):
        raise EditError('invalid', 'Expected revision, operation_id and one cover image')
    return service.upload(actor, project_id, dict(request.form), request.files['file'].stream)


@project_covers_bp.get('/<project_id>/cover/content')
@project_session('project_covers')
def content(service, actor, project_id):
    if set(request.args) - {'revision'} or any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise EditError('invalid', 'Only one cover revision query is supported')
    data, mime, revision = service.content(actor, project_id, request.args.get('revision'))
    # Authorized on every request, including previously cached content. A public
    # or immutable cache would leak a cover after access is revoked.
    return Response(data, mimetype=mime, headers={
        'Cache-Control': 'no-store', 'ETag': '"' + revision + '"',
        'X-Content-Type-Options': 'nosniff'})


@project_covers_bp.get('/<project_id>/cover/thumbnail')
@project_session('project_covers')
def thumbnail(service, actor, project_id):
    if set(request.args) - {'revision'} or any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise EditError('invalid', 'Only one cover revision query is supported')
    data, mime, digest = service.thumbnail(actor, project_id, request.args.get('revision'))
    return Response(data, mimetype=mime, headers={
        'Cache-Control': 'no-store', 'ETag': '"' + digest + '"',
        'X-Content-Type-Options': 'nosniff'})
