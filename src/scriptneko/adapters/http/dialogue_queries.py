"""Session adapter for bounded, project-scoped dialogue query pages."""
from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

dialogue_queries_bp = Blueprint('dialogue_queries_v1', __name__, url_prefix='/api/v1/projects')
authorized = project_session('dialogue_queries')


def arguments():
    if any(len(values) != 1 for _, values in request.args.lists()):
        raise EditError('invalid', 'Duplicate query parameter')
    return request.args.to_dict()


@dialogue_queries_bp.get('/<project_id>/documents/<document_id>/entries')
@authorized
def entries(service, actor, project_id, document_id):
    return service.read(actor, project_id, 'entries', arguments(), document_id)


@dialogue_queries_bp.get('/<project_id>/dialogue-search')
@authorized
def search(service, actor, project_id):
    return service.read(actor, project_id, 'search', arguments())


@dialogue_queries_bp.get('/<project_id>/dialogue-matches')
@authorized
def matches(service, actor, project_id):
    return service.read(actor, project_id, 'matches', arguments())


@dialogue_queries_bp.get('/<project_id>/dialogue-matching-files')
@authorized
def files(service, actor, project_id):
    return service.read(actor, project_id, 'matching-files', arguments())


@dialogue_queries_bp.get('/<project_id>/hook-index')
@authorized
def hook_index(service, actor, project_id):
    return service.read(actor, project_id, 'hook-index', arguments())
