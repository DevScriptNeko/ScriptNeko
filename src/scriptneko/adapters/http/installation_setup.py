"""First-run browser UI: loopback + launcher capability + session CSRF."""
import secrets
from flask import Blueprint, current_app, jsonify, redirect, render_template, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.browser_transport import direct_local
from scriptneko.services.installation_setup import SetupError
from scriptneko.services.accounts import AccountError
from .accounts import account_error

setup_bp = Blueprint('installation_setup_v1', __name__)


def boundary(function):
    function._access_policy = 'installation-setup'
    function._authorizes_before_body = True
    return function


def service():
    return current_app.extensions['scriptneko'].installation_setup


def local_only():
    if not direct_local(peer=request.remote_addr, host=request.host_url, headers=request.headers):
        raise SetupError('local_setup_required', 'First setup requires a direct local connection or SSH loopback tunnel', 403)
    if request.args:
        raise SetupError('invalid_query', 'Setup does not accept URL query parameters')


@setup_bp.before_app_request
def body_limit():
    if request.blueprint == setup_bp.name:
        request.max_content_length = 8192


@setup_bp.get('/setup')
@boundary
def page():
    local_only()
    if service().administrator.exists():
        return redirect('/login')
    session['csrf_token'] = secrets.token_urlsafe(32)
    response = current_app.make_response(render_template('@host/installation-setup.html'))
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response


@setup_bp.get('/api/v1/setup')
@boundary
def read():
    local_only()
    return jsonify(success=True, **service().options(request.headers.get('X-ScriptNeko-Setup')))


@setup_bp.post('/api/v1/setup')
@boundary
def complete():
    local_only()
    token = request.headers.get('X-ScriptNeko-Setup')
    service().require(token)  # Never parse credentials without local capability.
    data = request.get_json(silent=True)
    outcome = service().complete(token, data)
    destination = '/login'
    try:
        credentials = current_app.extensions['scriptneko'].sessions.login(
            {'username': outcome['username'], 'password': data['password'], 'challenges': {}},
            session.get('csrf_token'), request.remote_addr)
    except AccountError:
        # A configured challenge can still require the normal sign-in page.
        pass
    except Exception:
        # The account is committed even if session storage is temporarily down.
        current_app.extensions['scriptneko'].error_logger.error('setup_signin_unavailable')
    else:
        session.clear()
        session.update(credentials)
        session['csrf_token'] = secrets.token_urlsafe(32)
        session.permanent = True
        destination = '/'
    response = jsonify(success=True, redirect=destination,
                       preferences_warning=outcome['preferences_warning'])
    response.set_cookie('scriptneko_ui_language', outcome['language'], max_age=31536000,
                        secure=request.is_secure, httponly=False, samesite='Lax', path='/')
    return response


@setup_bp.errorhandler(SetupError)
def setup_error(error):
    return jsonify(success=False, code=error.code, error=str(error)), error.status


@setup_bp.errorhandler(AccountError)
def account_failure(error):
    return account_error(error)


@setup_bp.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return jsonify(success=False, code='too_large', error='Setup request exceeds 8 KiB'), 413


def install(app, setup):
    app.extensions['scriptneko'].installation_setup = setup
    app.register_blueprint(setup_bp)
