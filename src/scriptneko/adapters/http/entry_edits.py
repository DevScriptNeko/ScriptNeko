"""Single browser edit command; identity and surface are owned by the host."""
from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

entry_edits_bp = Blueprint('entry_edits_v1', __name__, url_prefix='/api/v1/projects')


@entry_edits_bp.patch('/<project_id>/documents/<document_id>/entries/<int:entry_id>')
@project_session('edits')
def update(service, actor, project_id, document_id, entry_id):
    if request.args:
        raise EditError('invalid', 'Unsupported query')
    # Audit the transport peer, never a client-supplied forwarding header.
    return service.update_entry(actor, project_id, document_id, entry_id,
                                request.get_json(silent=True), ip=request.remote_addr or 'UNKNOWN')
