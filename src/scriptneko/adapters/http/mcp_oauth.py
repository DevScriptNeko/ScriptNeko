"""RFC discovery/OAuth protocol and separate browser consent/account adapters."""

from collections import OrderedDict
import sqlite3
import threading
import time
from urllib.parse import urlencode
from flask import Blueprint, jsonify, redirect, render_template, request, session
from werkzeug.exceptions import RequestEntityTooLarge
from scriptneko.services.mcp_oauth import OAuthError, CAPABILITY
from .projects import authenticated


def protocol(function):
    function._access_policy = 'mcp-protocol'
    return function


def unique_parameters(values, allowed):
    if set(values) - allowed or any(len(values.getlist(key)) != 1 for key in values):
        raise OAuthError('invalid_request', 'Unsupported or duplicate OAuth parameter')
    result = values.to_dict()
    if any(len(key) > 100 or len(value) > 4096 for key, value in result.items()):
        raise OAuthError('invalid_request', 'OAuth parameter exceeds limit')
    return result


def install(app, oauth):
    oauth_bp = Blueprint('mcp_oauth_v1', __name__)
    consent_bp = Blueprint('mcp_consent_v1', __name__)
    account_bp = Blueprint('mcp_account_v1', __name__)
    counters, lock = OrderedDict(), threading.Lock()

    @app.before_request
    def bound_oauth_request():
        if request.blueprint not in {oauth_bp.name, consent_bp.name, account_bp.name}:
            return None
        request.max_content_length = 32 * 1024
        request.max_form_memory_size = 32 * 1024
        if len(request.query_string) > 8192:
            raise OAuthError('invalid_request', 'OAuth query exceeds limit')
        if request.blueprint == oauth_bp.name:
            now = time.monotonic()
            key = request.remote_addr or 'unknown'
            with lock:
                started, count = counters.get(key, (now, 0))
                if now - started >= 60:
                    started, count = now, 0
                counters[key] = (started, count + 1)
                counters.move_to_end(key)
                while len(counters) > 2048:
                    counters.popitem(last=False)
            if count >= 120:
                raise OAuthError('temporarily_unavailable', 'OAuth rate limit reached', status=429)

    @app.after_request
    def private_oauth_response(response):
        if request.blueprint in {oauth_bp.name, consent_bp.name, account_bp.name}:
            response.headers['Cache-Control'] = 'no-store'
            response.headers['Pragma'] = 'no-cache'
            # A no-referrer document makes browsers send Origin: null on
            # native form POSTs. Keep the consent POST same-origin, while
            # sending no referrer to a separate client on the redirect.
            consent_form = (request.method == 'GET' and request.endpoint == 'mcp_oauth_v1.authorize'
                            and response.status_code == 200 and response.mimetype == 'text/html')
            response.headers['Referrer-Policy'] = 'same-origin' if consent_form else 'no-referrer'
        return response

    def error_response(error):
        return jsonify(error=error.code, error_description=error.description), error.status

    for blueprint in (oauth_bp, consent_bp, account_bp):
        blueprint.register_error_handler(OAuthError, error_response)
        blueprint.register_error_handler(RequestEntityTooLarge, lambda error: (
            jsonify(error='invalid_request', error_description='OAuth request exceeds 32 KiB'), 413))
        blueprint.register_error_handler(sqlite3.Error, lambda error: (
            jsonify(error='temporarily_unavailable', error_description='OAuth storage is unavailable; restart authorization'), 503))

    @oauth_bp.get('/.well-known/oauth-protected-resource/mcp')
    @oauth_bp.get('/.well-known/oauth-protected-resource')
    @protocol
    def protected_resource():
        if request.args:
            raise OAuthError('invalid_request', 'Metadata does not accept query parameters')
        return jsonify(oauth.metadata(protected=True))

    @oauth_bp.get('/.well-known/oauth-authorization-server')
    @protocol
    def authorization_server():
        if request.args:
            raise OAuthError('invalid_request', 'Metadata does not accept query parameters')
        return jsonify(oauth.metadata())

    @oauth_bp.get('/oauth/authorize')
    @protocol
    def authorize():
        if 'request_id' in request.args:
            values = unique_parameters(request.args, {'request_id'})
            if not CAPABILITY.fullmatch(values['request_id']):
                raise OAuthError('invalid_request', 'Invalid login continuation')
            if not session.get('user_id'):
                return redirect('/login?' + urlencode({'next': '/oauth/authorize?' + urlencode(values)}))
            try:
                prepared = oauth.resume_consent(values['request_id'], dict(session))
            except OAuthError as error:
                if error.code in {'access_denied', 'invalid_grant'}:
                    return redirect('/login?' + urlencode({'next': '/oauth/authorize?' + urlencode(values)}))
                raise
            return render_template('@host/mcp-consent.html', consent=prepared)
        parameters = unique_parameters(request.args, {'response_type', 'client_id', 'redirect_uri', 'resource',
            'scope', 'state', 'code_challenge', 'code_challenge_method'})
        oauth.validate_authorization(parameters)
        if not session.get('user_id'):
            return redirect('/login?' + urlencode({'next': oauth.defer_authorization(parameters)}))
        try:
            prepared = oauth.prepare_consent(parameters, dict(session))
        except OAuthError as error:
            if error.code in {'access_denied', 'invalid_grant'}:
                return redirect('/login?' + urlencode({'next': oauth.defer_authorization(parameters)}))
            raise
        return render_template('@host/mcp-consent.html', consent=prepared)

    @consent_bp.post('/oauth/consent')
    @authenticated
    def consent():
        if request.args or request.mimetype != 'application/x-www-form-urlencoded':
            raise OAuthError('invalid_request', 'Consent requires a form')
        values = request.form
        if (set(values) - {'request_id', 'project_ids', 'decision', 'csrf_token', 'allow_write'}
                or any(len(values.getlist(key)) != 1 for key in values if key != 'project_ids')
                or values.get('decision') not in {'allow', 'deny'}
                or values.get('allow_write') not in {None, 'true'}):
            raise OAuthError('invalid_request', 'Invalid consent form')
        location = oauth.consent(values.get('request_id'), values.getlist('project_ids'), dict(session),
                                 approve=values.get('decision') == 'allow', allow_write=values.get('allow_write') == 'true')
        return redirect(location, code=303)

    @consent_bp.get('/oauth/consent/projects')
    @authenticated
    def consent_projects():
        values = unique_parameters(request.args, {'request_id', 'offset', 'q'})
        try:
            offset = int(values.get('offset', '0'))
        except ValueError:
            raise OAuthError('invalid_request', 'Invalid consent offset') from None
        return jsonify(oauth.consent_projects(values.get('request_id'), dict(session), offset=offset, query=values.get('q', '')))

    def form(allowed):
        if request.args or request.mimetype != 'application/x-www-form-urlencoded' or request.headers.get('Authorization'):
            raise OAuthError('invalid_request', 'OAuth public client requires form parameters')
        return unique_parameters(request.form, allowed)

    @oauth_bp.post('/oauth/token')
    @protocol
    def token():
        values = form({'grant_type', 'client_id', 'code', 'redirect_uri', 'resource', 'code_verifier', 'refresh_token', 'scope'})
        grant_type = values.get('grant_type')
        if grant_type == 'authorization_code':
            if set(values) != {'grant_type', 'client_id', 'code', 'redirect_uri', 'resource', 'code_verifier'}:
                raise OAuthError('invalid_request', 'Expected authorization code parameters')
            result = oauth.exchange_code(values['code'], values['client_id'], values['redirect_uri'], values['resource'], values['code_verifier'])
        elif grant_type == 'refresh_token':
            if (not {'grant_type', 'client_id', 'refresh_token', 'resource'} <= set(values)
                    or set(values) - {'grant_type', 'client_id', 'refresh_token', 'resource', 'scope'}):
                raise OAuthError('invalid_request', 'Expected refresh token parameters')
            result = oauth.refresh(values['refresh_token'], values['client_id'], values['resource'], values.get('scope'))
        else:
            raise OAuthError('unsupported_grant_type', 'Only code and refresh grants are supported')
        return jsonify(result)

    @oauth_bp.post('/oauth/revoke')
    @protocol
    def revoke():
        values = form({'client_id', 'token', 'token_type_hint'})
        if (not {'client_id', 'token'} <= set(values)
                or values.get('token_type_hint') not in {None, 'access_token', 'refresh_token'}):
            raise OAuthError('invalid_request', 'Invalid revocation parameters')
        oauth.revoke_token(values['token'], values['client_id'])
        return '', 200

    @account_bp.get('/api/v1/self/mcp-connections')
    @authenticated
    def connections():
        if request.args:
            raise OAuthError('invalid_request', 'Unsupported query')
        return jsonify(oauth.connections(dict(session)))

    @account_bp.delete('/api/v1/self/mcp-connections/<grant_id>')
    @authenticated
    def revoke_connection(grant_id):
        if request.args or (request.content_length and request.get_json(silent=True) != {}):
            raise OAuthError('invalid_request', 'Expected no body or an empty JSON object')
        return jsonify(oauth.revoke_connection(grant_id, dict(session)))

    app.register_blueprint(oauth_bp)
    app.register_blueprint(consent_bp)
    app.register_blueprint(account_bp)
