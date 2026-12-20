"""Versioned authenticated project-package resources, uploads and progress."""
from flask import Blueprint, Response, current_app, jsonify, request, send_file, session, stream_with_context

from scriptneko.services.projects import ProjectError
from .projects import authenticated

project_packages_bp = Blueprint('project_packages_v1', __name__, url_prefix='/api/v1')


def body_limit():
    if request.blueprint != 'project_packages_v1':
        return
    from scriptneko.adapters.project_package_transfers import PART_BYTES
    request.max_content_length = PART_BYTES if request.endpoint == 'project_packages_v1.upload_part' else 256 * 1024


def install_limits(app):
    """Register before security can read and cache a JSON/CSRF body."""
    app.before_request(body_limit)


def service():
    return current_app.extensions['scriptneko'].project_packages


def command():
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        raise ProjectError('invalid', 'Expected a JSON object')
    return value


def result(operation):
    response = jsonify(success=True, operation=operation)
    response.headers['Cache-Control'] = 'no-store'
    return response


@project_packages_bp.post('/projects/<project_id>/packages')
@authenticated
def export_project(project_id):
    return result(service().export(session.get('user_id'), project_id, command())), 202


@project_packages_bp.get('/projects/<project_id>/packages/extensions')
@authenticated
def retained_extensions(project_id):
    response = jsonify(success=True, items=service().extensions(session.get('user_id'), project_id))
    response.headers['Cache-Control'] = 'no-store'
    return response


@project_packages_bp.post('/projects/<project_id>/packages/extensions')
@authenticated
def restore_extensions(project_id):
    response = jsonify(service().restore_extensions(session.get('user_id'), project_id, command()))
    response.headers['Cache-Control'] = 'no-store'
    return response


@project_packages_bp.get('/projects/<project_id>/packages/ai-history')
@authenticated
def archived_ai_history(project_id):
    if request.args.keys() - {'limit', 'offset'}:
        raise ProjectError('invalid', 'Unsupported archive query')
    try:
        limit, offset = int(request.args.get('limit', '25')), int(request.args.get('offset', '0'))
    except ValueError as error:
        raise ProjectError('invalid', 'Invalid archive pagination') from error
    response = jsonify(service().ai_history(session.get('user_id'), project_id, limit, offset))
    response.headers['Cache-Control'] = 'no-store'
    return response


@project_packages_bp.get('/projects/<project_id>/packages/ai-history/<int:position>')
@authenticated
def archived_ai_history_detail(project_id, position):
    response = jsonify(service().ai_history_detail(session.get('user_id'), project_id, position))
    response.headers['Cache-Control'] = 'no-store'
    return response


@project_packages_bp.post('/project-packages/imports')
@authenticated
def start_import():
    return result(service().upload(session.get('user_id'), command())), 201


@project_packages_bp.get('/project-packages/operations/<identity>')
@authenticated
def operation(identity):
    return result(service().get(session.get('user_id'), identity))


@project_packages_bp.put('/project-packages/operations/<identity>/parts/<int:position>')
@authenticated
def upload_part(identity, position):
    from scriptneko.adapters.project_package_transfers import PART_BYTES
    if request.mimetype != 'application/octet-stream' or request.content_length is None or request.content_length > PART_BYTES:
        raise ProjectError('too_large', 'Upload parts require bounded octet-stream content')
    return result(service().part(session.get('user_id'), identity, position,
                                 request.get_data(), request.headers.get('X-Content-SHA256')))


@project_packages_bp.post('/project-packages/operations/<identity>/validate')
@authenticated
def validate_import(identity):
    if command():
        raise ProjectError('invalid', 'Validation does not accept options')
    return result(service().validate(session.get('user_id'), identity)), 202


@project_packages_bp.post('/project-packages/operations/<identity>/apply')
@authenticated
def apply_import(identity):
    return result(service().apply(session.get('user_id'), identity, command())), 202


@project_packages_bp.get('/project-packages/operations/<identity>/events')
@authenticated
def progress(identity):
    actor_id = session.get('user_id')
    runtime = current_app.extensions['scriptneko']
    credentials = {key: session.get(key) for key in ('user_id', 'auth_session', 'auth_stamp')}
    service().get(actor_id, identity)  # Reject unauthorized requests before headers.
    try:
        revision = int(request.headers.get('Last-Event-ID', '0'))
        if revision < 0:
            raise ValueError()
    except ValueError as error:
        raise ProjectError('invalid', 'Invalid progress event revision') from error
    response = Response(stream_with_context(service().events(actor_id, identity, revision,
                        authorize=lambda: runtime.sessions.current(credentials) is not None)), mimetype='text/event-stream')
    response.headers.update({'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})
    return response


@project_packages_bp.get('/project-packages/operations/<identity>/content')
@authenticated
def download(identity):
    path, name = service().content(session.get('user_id'), identity)
    response = send_file(path, as_attachment=True, download_name=name, mimetype='application/zip',
                         conditional=True, max_age=0)
    response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})
    return response


@project_packages_bp.delete('/project-packages/operations/<identity>')
@authenticated
def discard(identity):
    response = jsonify(service().discard(session.get('user_id'), identity))
    response.headers['Cache-Control'] = 'no-store'
    return response
