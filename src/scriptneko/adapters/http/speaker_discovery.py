"""Read-only recipe-based discovery, protected by project admin authority and CSRF."""

from flask import Blueprint, request
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.edits import EditError
from .project_session import project_session

speaker_discovery_bp = Blueprint('speaker_discovery_v1', __name__, url_prefix='/api/v1/projects')


@speaker_discovery_bp.before_app_request
def bound_request():
    # Registered before the shared CSRF JSON decoder, so chunked requests with
    # no Content-Length receive the same bound as normal browser requests.
    if request.endpoint == 'speaker_discovery_v1.discover':
        # A terminated WSGI stream can return a prefix at its bound. Read one
        # extra byte to distinguish over-limit input from malformed JSON.
        request.max_content_length = 256 * 1024 + 1
        if (request.content_length is not None and request.content_length > 256 * 1024
                or len(request.get_data(cache=True)) > 256 * 1024):
            raise RequestEntityTooLarge()
        request.max_content_length = 256 * 1024


@speaker_discovery_bp.errorhandler(RequestEntityTooLarge)
def request_too_large(error):
    return dict(success=False, code='too_large', error='Discovery request exceeds 256 KiB'), 413


@speaker_discovery_bp.post('/<project_id>/speaker-discovery')
@project_session('speaker_discovery')
def discover(service, actor, project_id):
    if request.args:
        raise EditError('invalid', 'Query parameters are not supported')
    if request.content_length is not None and request.content_length > 256 * 1024:
        raise EditError('too_large', 'Discovery request exceeds 256 KiB')
    return service.discover(actor, project_id, request.get_json(silent=True))
