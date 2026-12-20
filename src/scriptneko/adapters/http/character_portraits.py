"""Canonical revisioned character portraits, session and CSRF protected."""
from flask import Blueprint, Response, request
from scriptneko.services.edits import EditError
from .project_session import project_session

character_portraits_bp = Blueprint('character_portraits_v1', __name__, url_prefix='/api/v1/projects')


@character_portraits_bp.get('/<project_id>/characters')
@project_session('character_portraits')
def characters(service, actor, project_id):
    if request.args:
        raise EditError('invalid', 'Characters accept no query fields')
    return service.list(actor, project_id)


@character_portraits_bp.route('/<project_id>/characters/<character_id>/portrait', methods=['GET', 'PUT', 'DELETE'])
@project_session('character_portraits')
def portrait(service, actor, project_id, character_id):
    if request.args:
        raise EditError('invalid', 'Portrait metadata accepts no query fields')
    if request.method == 'GET':
        return service.read(actor, project_id, character_id)
    if request.method == 'DELETE':
        return service.remove(actor, project_id, character_id, request.get_json(silent=True))
    request.max_content_length = 5 * 1024 * 1024 + 65536
    if (set(request.form) != {'revision', 'operation_id'} or set(request.files) != {'file'}
            or any(len(request.form.getlist(key)) != 1 for key in request.form)
            or len(request.files.getlist('file')) != 1):
        raise EditError('invalid', 'Expected revision, operation_id and one portrait')
    return service.upload(actor, project_id, character_id, dict(request.form), request.files['file'].stream)


@character_portraits_bp.get('/<project_id>/characters/<character_id>/portrait/content')
@project_session('character_portraits')
def content(service, actor, project_id, character_id):
    if set(request.args) - {'revision'} or any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise EditError('invalid', 'Only one portrait revision query is supported')
    data, mime, revision = service.content(actor, project_id, character_id, request.args.get('revision'))
    return Response(data, mimetype=mime, headers={'Cache-Control': 'no-store',
                    'ETag': '"' + revision + '"', 'X-Content-Type-Options': 'nosniff'})


@character_portraits_bp.get('/<project_id>/characters/<character_id>/portrait/thumbnail')
@project_session('character_portraits')
def thumbnail(service, actor, project_id, character_id):
    if set(request.args) - {'revision'} or any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise EditError('invalid', 'Only one portrait revision query is supported')
    data, mime, digest = service.thumbnail(actor, project_id, character_id, request.args.get('revision'))
    return Response(data, mimetype=mime, headers={
        'Cache-Control': 'no-store', 'ETag': '"' + digest + '"',
        'X-Content-Type-Options': 'nosniff'})
