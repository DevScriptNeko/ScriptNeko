from functools import wraps
from flask import session, redirect, url_for, jsonify, request, g, current_app

def current_user():
    uid = session.get('user_id')
    if not uid:
        return None
    user = g.get('auth_user')
    if user and user['id'] == uid:
        return user
    return current_app.extensions['scriptneko'].sessions.current(session)

def is_admin():
    return session.get('user_role') == 'admin'

def _wants_json():
    return request.is_json or request.path.startswith('/api') or request.headers.get('X-Requested-With') == 'XMLHttpRequest'

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('user_id'):
            if _wants_json():
                return jsonify({'success': False, 'error': 'Not authenticated'}), 401
            return redirect(url_for('sessions_v1.login_page'))
        return f(*args, **kwargs)
    decorated._access_policy = 'login'
    return decorated

def admin_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('user_id'):
            if _wants_json():
                return jsonify({'success': False, 'error': 'Not authenticated'}), 401
            return redirect(url_for('sessions_v1.login_page'))
        if session.get('user_role') != 'admin':
            if _wants_json():
                return jsonify({'success': False, 'error': 'Admin only'}), 403
            return jsonify({'success': False, 'error': 'Admin only'}), 403
        return f(*args, **kwargs)
    decorated._access_policy = 'admin'
    return decorated


def get_client_ip():
    """Audit the transport peer; client headers are not trusted proxy configuration."""
    # Forwarding headers do not establish trust. Remote peers cannot choose
    # their audit identity. Explicit proxy topology is configured in E02/E10.
    return request.remote_addr or 'UNKNOWN'
