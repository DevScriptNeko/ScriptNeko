"""Reviewed document writes with host-owned identity, surface and audit peer."""
from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

review_edits_bp = Blueprint('review_edits_v1', __name__, url_prefix='/api/v1/projects')


@review_edits_bp.post('/<project_id>/documents/<document_id>/review-edits')
@project_session('edits')
def save(service, actor, project_id, document_id):
    if request.args:
        raise EditError('invalid', 'Unsupported query')
    return service.update_review(actor, project_id, document_id,
                                 request.get_json(silent=True), ip=request.remote_addr or 'UNKNOWN')
