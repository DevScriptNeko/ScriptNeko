"""Authenticated recipe source browser and admin-only storage name hints."""
import sqlite3
from flask import Blueprint, current_app, request, session
from scriptneko.services.projects import ProjectError
from .projects import authenticated

recipe_sources_bp = Blueprint('recipe_sources_v1', __name__, url_prefix='/api/v1/projects')


def service():
    return current_app.extensions['scriptneko'].recipe_sources


def query(allowed=()):
    if set(request.args) - set(allowed) or any(len(request.args.getlist(k)) != 1 for k in request.args):
        raise ProjectError('invalid', 'Unsupported query')


@recipe_sources_bp.get('/storage-folders')
@authenticated
def folders():
    query()
    return service().folders(session.get('user_id'))


@recipe_sources_bp.get('/<project_id>/recipe-sources')
@authenticated
def files(project_id):
    query()
    return service().files(session.get('user_id'), project_id)


@recipe_sources_bp.get('/<project_id>/recipe-sources/content')
@authenticated
def read(project_id):
    query(('source_key', 'encoding'))
    return service().read(session.get('user_id'), project_id, request.args.get('source_key'), request.args.get('encoding', 'utf-8'))


@recipe_sources_bp.errorhandler(sqlite3.Error)
def database_error(error):
    from .projects import project_error
    return project_error(ProjectError('unavailable', 'Sample database unavailable'))
