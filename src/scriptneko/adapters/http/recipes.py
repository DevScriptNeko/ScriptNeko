"""Admin catalog and conditional recipe commands (Recipes/v1)."""
from dataclasses import asdict
import sqlite3
from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.projects import ProjectError
from scriptneko.services.recipe_previews import PreviewError, MAX_RECIPE_BYTES
from scriptneko.services.recipe_samples import MAX_SAMPLE_BYTES
from .projects import authenticated, authorizes_before_body, project_error

recipes_bp = Blueprint('recipes_v1', __name__, url_prefix='/api/v1/recipes')


@recipes_bp.before_app_request
def limit_body():
    if request.blueprint == recipes_bp.name:
        request.max_content_length = (MAX_SAMPLE_BYTES + MAX_RECIPE_BYTES) * 6 + 4096


def service():
    return current_app.extensions['scriptneko'].recipes


def query(allowed=()):
    if set(request.args) != set(allowed) or any(len(request.args.getlist(k)) != 1 for k in request.args):
        raise ProjectError('invalid', 'Unsupported query')


@recipes_bp.get('')
@authenticated
def list_recipes():
    service().authorize(session.get('user_id'))
    query()
    return service().list(session.get('user_id'))


@recipes_bp.get('/item')
@authenticated
def get_recipe():
    service().authorize(session.get('user_id'))
    query(('name',))
    return service().get(session.get('user_id'), request.args['name'])


@recipes_bp.post('')
@recipes_bp.delete('/item')
@authenticated
@authorizes_before_body
def command():
    service().authorize(session.get('user_id'))
    query()
    try:
        return service().execute(session.get('user_id'), request.get_json(silent=True),
                                 delete=request.method == 'DELETE')
    except (ProjectError, RequestEntityTooLarge):
        raise
    except Exception as error:
        current_app.extensions['scriptneko'].error_logger.error('recipe_command_failed')
        raise ProjectError('unavailable', 'Recipe operation unavailable; retry the same command') from error


@recipes_bp.errorhandler(PreviewError)
def invalid_preview(error):
    return dict(success=False, code=error.code, error=str(error), diagnostic=asdict(error.diagnostic)), 400


@recipes_bp.errorhandler(sqlite3.Error)
@recipes_bp.errorhandler(OSError)
def unavailable(error):
    return project_error(ProjectError('unavailable', 'Recipe storage unavailable'))


@recipes_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError('too_large', 'Recipe request exceeds size limit'))
