"""Project-scoped session API. No filesystem paths or actors from request data."""

from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

document_imports_bp = Blueprint('document_imports_v1', __name__, url_prefix='/api/v1/projects')
authorized = project_session('document_imports')


def body():
    if request.args:
        raise EditError('invalid', 'Query parameters are not supported')
    return request.get_json(silent=True)


@document_imports_bp.post('/<project_id>/import-plans')
@authorized
def preview(service, actor, project_id):
    return service.preview(actor, project_id, body())


@document_imports_bp.post('/<project_id>/import-plans/<plan_id>/apply')
@authorized
def apply(service, actor, project_id, plan_id):
    return service.apply(actor, project_id, plan_id, body())


@document_imports_bp.post('/<project_id>/document-sync')
@authorized
def sync(service, actor, project_id):
    return service.sync(actor, project_id, body())
