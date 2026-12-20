"""Bounded recipe preview and raw local sample endpoints, session + CSRF."""
from dataclasses import asdict
import sqlite3
from flask import Blueprint, current_app, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.projects import ProjectError
from scriptneko.services.recipe_previews import PreviewError, MAX_RECIPE_BYTES
from scriptneko.services.recipe_samples import MAX_SAMPLE_BYTES
from .projects import authenticated, authorizes_before_body, project_error

recipe_previews_bp = Blueprint('recipe_previews_v1', __name__, url_prefix='/api/v1/recipes')


@recipe_previews_bp.before_app_request
def limit_body():
    # Registered before the host CSRF/JSON middleware, which may parse JSON.
    if request.blueprint == recipe_previews_bp.name:
        request.max_content_length = (MAX_SAMPLE_BYTES if request.endpoint.endswith('.decode')
                                      else (MAX_SAMPLE_BYTES + MAX_RECIPE_BYTES) * 6 + 1024)


def service():
    return current_app.extensions['scriptneko'].recipe_previews


def query(allowed=()):
    if set(request.args) - set(allowed) or any(len(request.args.getlist(k)) != 1 for k in request.args):
        raise ProjectError('invalid', 'Unsupported query')


@recipe_previews_bp.post('/preview')
@authenticated
@authorizes_before_body
def preview():
    service().authorize(session.get('user_id'))
    query()
    return service().preview(session.get('user_id'), request.get_json(silent=True))


@recipe_previews_bp.post('/samples/inspect')
@authenticated
@authorizes_before_body
def inspect():
    service().authorize(session.get('user_id'))
    query()
    return service().inspect(session.get('user_id'), request.get_json(silent=True))


@recipe_previews_bp.post('/samples/decode')
@authenticated
@authorizes_before_body
def decode():
    service().authorize(session.get('user_id'))
    query(('encoding', 'template_type'))
    if 'template_type' in request.args and 'encoding' in request.args:
        raise ProjectError('invalid', 'Binary sample format does not accept a text encoding')
    if request.mimetype != 'application/octet-stream':
        raise ProjectError('invalid', 'Expected application/octet-stream')
    raw = request.stream.read(MAX_SAMPLE_BYTES + 1)
    return service().decode(session.get('user_id'), raw, request.args.get('encoding', 'utf-8'),
                            request.args.get('template_type'))


@recipe_previews_bp.errorhandler(PreviewError)
def invalid_preview(error):
    return dict(success=False, code=error.code, error=str(error), diagnostic=asdict(error.diagnostic)), 400


@recipe_previews_bp.errorhandler(sqlite3.Error)
def database_error(error):
    return project_error(ProjectError('unavailable', 'Recipe authorization unavailable'))


@recipe_previews_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return project_error(ProjectError('too_large', 'Recipe request exceeds size limit'))
