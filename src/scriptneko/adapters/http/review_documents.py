"""Member-only review preparation and canonical snapshot reads."""
from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

review_documents_bp = Blueprint('review_documents_v1', __name__, url_prefix='/api/v1/projects')


@review_documents_bp.post('/<project_id>/review-documents')
@project_session('review_documents')
def prepare(service, actor, project_id):
    if request.args:
        raise EditError('invalid', 'Unsupported query')
    return service.prepare(actor, project_id, request.get_json(silent=True))


@review_documents_bp.get('/<project_id>/documents/<document_id>/review')
@project_session('review_documents')
def read(service, actor, project_id, document_id):
    if set(request.args) - {'limit','offset','snapshot'} or any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise EditError('invalid', 'Unsupported query')
    try:
        limit, offset = int(request.args.get('limit','200')), int(request.args.get('offset','0'))
    except ValueError as error:
        raise EditError('invalid', 'Invalid pagination') from error
    return service.read(actor, project_id, document_id, limit=limit, offset=offset, snapshot=request.args.get('snapshot'))
