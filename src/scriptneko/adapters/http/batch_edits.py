"""Session-bound project batch commands; no client-selected actor or surface."""
from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

batch_edits_bp = Blueprint('batch_edits_v1', __name__, url_prefix='/api/v1/projects')


def body():
    if request.args:
        raise EditError('invalid', 'Unsupported query')
    return request.get_json(silent=True)


@batch_edits_bp.post('/<project_id>/batch-edits/<kind>/preview')
@project_session('batch_edits')
def preview(service, actor, project_id, kind):
    return service.preview(actor, project_id, kind, body())


@batch_edits_bp.post('/<project_id>/batch-edits/<kind>/apply')
@project_session('batch_edits')
def apply(service, actor, project_id, kind):
    return service.apply(actor, project_id, kind, body(), ip=request.remote_addr or 'UNKNOWN')
