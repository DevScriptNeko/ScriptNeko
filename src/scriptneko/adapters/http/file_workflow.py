"""File workflow v1, session identity and CSRF handled by the host."""
from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

file_workflow_bp = Blueprint('file_workflow_v1', __name__, url_prefix='/api/v1/projects')
authorized = project_session('file_workflow')


def no_query():
    if request.args:
        raise EditError('invalid', 'Unsupported query')


@file_workflow_bp.get('/<project_id>/workflow/members')
@authorized
def members(service, actor, project_id):
    no_query()
    return service.members(actor, project_id)


@file_workflow_bp.post('/<project_id>/workflow/resolve')
@authorized
def resolve(service, actor, project_id):
    no_query()
    return service.resolve(actor, project_id, request.get_json(silent=True))


@file_workflow_bp.route('/<project_id>/documents/<document_id>/workflow', methods=['GET', 'PATCH'])
@authorized
def workflow(service, actor, project_id, document_id):
    no_query()
    if request.method == 'GET':
        return service.read(actor, project_id, document_id)
    return service.update(actor, project_id, document_id, request.get_json(silent=True))
