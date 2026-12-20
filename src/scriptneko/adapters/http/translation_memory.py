"""Read-only POST keeps dialogue content out of request URLs and access logs."""
from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

translation_memory_bp = Blueprint('translation_memory_v1', __name__, url_prefix='/api/v1/projects')
authorized = project_session('translation_memory')


def lookup(service, actor, project_id, surface):
    if request.args:
        raise EditError('invalid', 'Send source in the JSON body; query parameters are not supported')
    return service.suggest(actor, project_id, request.get_json(silent=True), surface=surface)


@translation_memory_bp.post('/<project_id>/translation-memory/suggestions')
@authorized
def editor(service, actor, project_id):
    return lookup(service, actor, project_id, 'editor')


@translation_memory_bp.post('/<project_id>/review/translation-memory/suggestions')
@authorized
def review(service, actor, project_id):
    return lookup(service, actor, project_id, 'review')
