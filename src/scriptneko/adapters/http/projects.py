"""Versioned HTTP adapter; all project authorization lives in the service."""
import json
import sqlite3
from flask import Blueprint, current_app, jsonify, request, session
from werkzeug.formparser import FormDataParser
from scriptneko.services.projects import ProjectError

projects_bp = Blueprint('projects_v1', __name__, url_prefix='/api/v1/projects')


class ImportFormParser(FormDataParser):
    """Close partial multipart spools when decoding fails before Request owns them."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        factory = self.stream_factory
        self._opened = []

        def tracked(*args, **kwargs):
            stream = factory(*args, **kwargs)
            self._opened.append(stream)
            return stream

        self.stream_factory = tracked

    def parse(self, *args, **kwargs):
        result = None
        try:
            result = super().parse(*args, **kwargs)
            return result
        finally:
            retained = {id(file.stream) for _, file in result[2].items(multi=True)} if result else set()
            for stream in self._opened:
                if id(stream) not in retained:
                    stream.close()
            self._opened.clear()


def authenticated(function):
    function._access_policy = 'authenticated-service'
    return function


def authorizes_before_body(function):
    """The adapter applies its service policy before parsing a large body.

    The common JSON-shape callback must not preempt that authorization. Marked
    adapters retain responsibility for validating their decoded command shape.
    """
    function._authorizes_before_body = True
    return function


def service():
    return current_app.extensions['scriptneko'].projects


def payload(allowed):
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) - set(allowed):
        raise ProjectError('invalid', 'Expected JSON object with supported fields')
    return data


def project_error(error):
    statuses = {'invalid': 400, 'unauthenticated': 401, 'forbidden': 403, 'not_found': 404,
                'conflict': 409, 'native_language_bound': 409, 'unsupported_filesystem': 409,
                'too_large': 413, 'unavailable': 503}
    return jsonify(success=False, error=str(error), code=error.code), statuses[error.code]


@projects_bp.get('')
@authenticated
def list_projects():
    try:
        limit, offset = int(request.args.get('limit', 50)), int(request.args.get('offset', 0))
    except ValueError as exc:
        raise ProjectError('invalid', 'Invalid pagination') from exc
    return jsonify(service().list(session.get('user_id'), limit=limit, offset=offset))


@projects_bp.get('/<project_id>')
@authenticated
def get_project(project_id):
    return jsonify(service().get(session.get('user_id'), project_id))


@projects_bp.post('')
@authenticated
def create_project():
    data = payload({'folder', 'name', 'status', 'engine', 'templates', 'source_locale', 'target_locale', 'prompt_mode'})
    try:
        result = service().create(session.get('user_id'), data)
    except sqlite3.Error as error:
        raise ProjectError('unavailable', 'Project creation database unavailable; inspect projects before retrying') from error
    return jsonify(result), 201, {'Location': '/api/v1/projects/' + result['id']}


@projects_bp.post('/imports')
@authenticated
@authorizes_before_body
def import_project():
    try:
        runtime = current_app.extensions['scriptneko']
        actor = session.get('user_id')
        runtime.project_imports.authorize(actor)
        # Werkzeug otherwise rejects valid collections after 1000 parts. These
        # parser bounds are set only after current administrator authorization;
        # the global 64 MiB transport boundary remains in force.
        request.max_form_parts = runtime.project_archives.max_files + 7
        request.max_form_memory_size = 4 * 1024 * 1024
        request.form_data_parser_class = ImportFormParser
        fields = {'name', 'folder', 'upload_id'}
        options = {'source_locale', 'target_locale', 'import_kinds'}
        if any(len(request.form.getlist(key)) != 1 for key in request.form):
            raise ProjectError('invalid', 'Import fields must occur exactly once')
        values = request.form.to_dict()
        if 'import_kinds' in values:
            try:
                values['import_kinds'] = json.loads(values['import_kinds'])
            except (ValueError, RecursionError) as error:
                raise ProjectError('invalid', 'Expected a JSON array of import kinds') from error
        if set(request.files) == {'file'} and fields <= set(request.form) <= fields | options:
            if len(request.files.getlist('file')) != 1:
                raise ProjectError('invalid', 'Expected exactly one ZIP file')
            result, created = runtime.project_imports.upload(
                actor, values, request.files['file'].stream)
        elif (set(request.files) == {'files'}
              and fields | {'paths'} <= set(request.form) <= fields | options | {'paths'}):
            try:
                paths = json.loads(request.form['paths'])
            except (ValueError, RecursionError) as error:
                raise ProjectError('invalid', 'Expected an array of relative source paths') from error
            uploads = request.files.getlist('files')
            if (not isinstance(paths, list) or not paths or len(paths) != len(uploads)
                    or any(not isinstance(path, str) for path in paths)):
                raise ProjectError('invalid', 'Source paths must match the uploaded file collection')
            result, created = runtime.project_imports.upload(
                actor, values,
                files=list(zip(paths, (upload.stream for upload in uploads), strict=True)))
        else:
            raise ProjectError('invalid', 'Expected one ZIP or a file collection with relative paths')
    except sqlite3.Error as error:
        raise ProjectError('unavailable', 'Project import database unavailable') from error
    return jsonify(result), 201 if created else 200, {'Location': '/api/v1/projects/' + result['project']['id']}


@projects_bp.post('/<project_id>/finalize')
@authenticated
def finalize_project(project_id):
    try:
        return jsonify(current_app.extensions['scriptneko'].project_imports.finalize(
            session.get('user_id'), project_id, payload({'templates'}).get('templates')))
    except sqlite3.Error as error:
        raise ProjectError('unavailable', 'Project finalization database unavailable') from error


@projects_bp.route('/<project_id>/configuration', methods=['GET', 'PATCH'])
@authenticated
def configuration(project_id):
    from scriptneko.services.project_configuration import FIELDS
    configuration = current_app.extensions['scriptneko'].project_configuration
    try:
        if request.method == 'GET':
            return jsonify(configuration.read(session.get('user_id'), project_id))
        return jsonify(configuration.update(session.get('user_id'), project_id, payload(FIELDS | {'revision'})))
    except sqlite3.Error as error:
        raise ProjectError('unavailable', 'Project configuration database unavailable') from error


@projects_bp.get('/<project_id>/sample')
@authenticated
def sample(project_id):
    if set(request.args) - {'id'} or len(request.args.getlist('id')) > 1:
        raise ProjectError('invalid', 'Unsupported sample query')
    try:
        return jsonify(current_app.extensions['scriptneko'].project_configuration.sample(
            session.get('user_id'), project_id, request.args.get('id')))
    except sqlite3.Error as error:
        raise ProjectError('unavailable', 'Project sample database unavailable') from error


@projects_bp.delete('/<project_id>')
@authenticated
def retire_project(project_id):
    try:
        service().retire(session.get('user_id'), project_id, delete_folder=payload({'delete_folder'}).get('delete_folder'))
    except sqlite3.Error as error:
        raise ProjectError('unavailable', 'Project retirement database unavailable; reload projects before retrying') from error
    return '', 204


@projects_bp.patch('/<project_id>/status')
@authenticated
def set_status(project_id):
    return jsonify(service().set_status(session.get('user_id'), project_id, payload({'status'}).get('status')))


@projects_bp.patch('/<project_id>/languages')
@authenticated
def set_languages(project_id):
    return jsonify(service().set_languages(session.get('user_id'), project_id,
        payload({'source_locale','target_locale'})))


@projects_bp.get('/<project_id>/members')
@authenticated
def members(project_id):
    return jsonify(items=service().members(session.get('user_id'), project_id))


@projects_bp.put('/<project_id>/members/<int:user_id>')
@authenticated
def assign(project_id, user_id):
    service().assign(session.get('user_id'), project_id, user_id)
    return '', 204


@projects_bp.delete('/<project_id>/members/<int:user_id>')
@authenticated
def revoke(project_id, user_id):
    service().assign(session.get('user_id'), project_id, user_id, remove=True)
    return '', 204


@projects_bp.patch('/<project_id>/members/<int:user_id>/ai-chat')
@authenticated
@authorizes_before_body
def member_ai_chat(project_id, user_id):
    uid = session.get('user_id')
    # Administrator authorization must precede JSON parsing and streaming.
    with service().unit_of_work() as work:
        service()._project(work.projects,uid,project_id,admin=True)
    request.max_content_length = 16*1024
    if (request.content_length and request.content_length > 16*1024
            or len(request.get_data(cache=True)) >= 16*1024):
        raise ProjectError('too_large','Assistant permission command exceeds its boundary')
    return jsonify(service().set_ai_chat(uid,project_id,user_id,
        payload({'operation_id','revision','allow_ai_chat','limits'})))


@projects_bp.get('/<project_id>/members/<int:user_id>/roles')
@authenticated
def roles(project_id, user_id):
    return jsonify(roles=service().roles(session.get('user_id'), project_id, user_id))


@projects_bp.put('/<project_id>/members/<int:user_id>/roles')
@authenticated
def replace_roles(project_id, user_id):
    return jsonify(roles=service().replace_roles(session.get('user_id'), project_id, user_id,
        payload({'roles'}).get('roles')))
