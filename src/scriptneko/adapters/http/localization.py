"""Public, read-only UI catalogs; never configuration, secrets or user content."""
from flask import Blueprint, current_app, jsonify, request
import re
from scriptneko.localization import CatalogError, LOCALE_PATTERN

localization_bp = Blueprint('localization_v1', __name__)


@localization_bp.get('/api/v1/localization')
def read():
    if set(request.args) - {'language'} or any(len(request.args.getlist(key)) != 1 for key in request.args):
        return jsonify(success=False, code='invalid_query', error='Unsupported query'), 400
    language = request.args.get('language', request.cookies.get('scriptneko_ui_language', 'en'))
    if not re.fullmatch(LOCALE_PATTERN, language):
        return jsonify(success=False, code='invalid_language', error='Invalid UI language'), 400
    try:
        response = jsonify(current_app.extensions['scriptneko'].localization.bundle(language))
    except CatalogError:
        current_app.extensions['scriptneko'].error_logger.error('localization_catalog_invalid')
        response = jsonify(success=False, code='catalog_invalid', error='English UI catalog is unavailable')
        response.status_code = 503
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


def install(app, registry):
    app.register_blueprint(localization_bp)
    app.context_processor(lambda: {'localization_bootstrap': registry.bundle(request.cookies.get('scriptneko_ui_language', 'en'))})
