"""Source-speaker inventory; character identity owns portraits."""
from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

speakers_bp = Blueprint('speakers_v1', __name__, url_prefix='/api/v1/projects')


@speakers_bp.get('/<project_id>/speakers')
@project_session('speakers')
def speakers(service, actor, project_id):
    if request.args:
        raise EditError('invalid', 'Unsupported speaker query')
    return service.list(actor, project_id)
