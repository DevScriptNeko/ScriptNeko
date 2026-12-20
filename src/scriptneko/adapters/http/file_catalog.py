"""File catalogue v1; no folders, query parameters or filesystem paths in input."""

from flask import Blueprint, request
from scriptneko.services.edits import EditError
from .project_session import project_session

file_catalog_bp = Blueprint("file_catalog_v1", __name__, url_prefix="/api/v1/projects")
authorized = project_session("file_catalog")


def no_query():
    if request.args:
        raise EditError("invalid", "Unsupported query")


@file_catalog_bp.get("/<project_id>/files")
@authorized
def files(service, actor, project_id):
    no_query()
    return service.list(actor, project_id)


@file_catalog_bp.get("/<project_id>/entries/<int:entry_id>/location")
@authorized
def location(service, actor, project_id, entry_id):
    no_query()
    return service.locate(actor, project_id, entry_id)
