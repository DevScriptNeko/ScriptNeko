"""
Dialogue Editor Blueprint – /editor/<folder>/
Works with ANY project file format via the project's template (extract_texts).
"""
import os
import sys
import secrets
from functools import wraps
from flask import (Blueprint, render_template, jsonify, request,
                   session, abort, redirect, url_for, current_app)

from auth import is_admin, current_user
from access_policy import member_access

editor_bp = Blueprint('editor', __name__, url_prefix='/editor')
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.guest_entry import guest_grant_key
from scriptneko.services.guest_policy import guest_authority, link_active
from scriptneko.adapters.http.project_page_context import page_project, editor_destination, login_destination
from scriptneko.resources import application_root


@editor_bp.errorhandler(404)
@editor_bp.errorhandler(400)
def unavailable_project_page(error):
    return render_template('@host/runtime/project-unavailable.html', status_code=error.code), error.code


def _guest_edit_allowed(folder: str) -> bool:
    proj = _get_project(folder)
    return bool(proj and (proj.get('allow_guest_edit') is True or link_active(proj)))


def _guest_unlocked(folder: str) -> bool:
    """Check the current project policy, including link generation and expiry."""
    project = page_project(folder)
    if not project:
        return False
    return bool(guest_authority(project.id, project.metadata,
                               session.get(guest_grant_key(project.id), '')))


def _effective_guest_access(folder: str) -> bool:
    """A capability link does not depend on the separate open/password flag."""
    return _guest_unlocked(folder)


def editor_login_required(f):
    """Permit current member or guest authority before rendering the editor."""
    @wraps(f)
    def decorated(*args, **kwargs):
        folder = kwargs.get('folder')
        if folder and _effective_guest_access(folder):
            return f(*args, **kwargs)
        if session.get('user_id'):
            return f(*args, **kwargs)
        if folder and _guest_edit_allowed(folder):
            # Entry verifies a capability or the separate project password.
            if '/api/' in request.path:
                return jsonify({'success': False, 'error': 'Password required', 'password_required': True}), 401
            from urllib.parse import urlencode
            values = dict(request.args)
            values['project_id'] = page_project(folder).id
            return redirect(url_for('editor.guest_access_page', folder=folder) + '?' + urlencode(values))
        if '/api/' in request.path:
            return jsonify({'success': False, 'error': 'Not authenticated'}), 401
        # Remember where we were headed so login can send us straight back —
        # otherwise a launcher/bookmark deep-linking into the editor dumps the
        # user on the home page after signing in.
        return redirect(url_for('sessions_v1.login_page', next=login_destination()))
    decorated._access_policy = 'editor_project'
    return decorated


def _check_access(folder: str) -> bool:
    if _effective_guest_access(folder):
        return True
    return member_access(folder)


def _download_allowed(folder: str) -> bool:
    """Who can use the ZIP download buttons — configurable per project in
    Settings > Access. Admins are always allowed, matching every other
    admin override in this file."""
    if is_admin():
        return True
    proj = _get_project(folder)
    if member_access(folder):
        return bool(proj is None or proj.get('download_allow_user', True))
    if _effective_guest_access(folder):
        return bool(proj and proj.get('download_allow_guest', False))
    return False


def _get_project(folder: str):
    # Read current project policy without scanning unrelated recipe files.
    project = page_project(folder)
    return project.metadata if project else None


# ---------------------------------------------------------------------------
# Guest landing – /<folder>/access (reachable while NOT logged in)
# ---------------------------------------------------------------------------

@editor_bp.route('/<folder>/access')
def guest_access_page(folder):
    import sqlite3
    from scriptneko.services.projects import ProjectError
    try:
        runtime = current_app.extensions['scriptneko']
        project = page_project(folder)
        if not project:
            raise ProjectError('not_found', 'Project not found')
        context = runtime.guest_entry.page(project.id, session.get('user_id'),
                                          session.get(guest_grant_key(project.id), ''))
    except sqlite3.Error as error:
        raise ProjectError('unavailable','Guest access database unavailable') from error
    # Always render this landing page: HTTP redirects would inherit a capability
    # fragment before the browser's entry script can remove it from the URL.
    return render_template('editor_access.html', **context, editor_url=editor_destination(project),
                           login_url=url_for('sessions_v1.login_page', next=editor_destination(project)),
                           auth_challenge_html=current_app.extensions['scriptneko'].plugins.challenge_html())


# ---------------------------------------------------------------------------
# Main editor page
# ---------------------------------------------------------------------------

def _presence_name(u) -> str:
    """Stable display name for the live-presence avatar row: the account's
    username when logged in, otherwise a per-session guest tag so the same
    anonymous visitor keeps the same badge across reloads/reconnects."""
    if u:
        return u['username']
    if 'guest_tag' not in session:
        session['guest_tag'] = secrets.token_hex(2)
    return f'Guest-{session["guest_tag"]}'


@editor_bp.route('/<folder>/')
@editor_login_required
def editor_page(folder):
    if not _check_access(folder):
        abort(403)
    project = page_project(folder)
    if not project:
        abort(404)
    u = current_user()
    proj = project.metadata
    user_roles = []
    member = member_access(folder)
    from scriptneko.domain.module_access import effective_modules
    with current_app.extensions['scriptneko'].project_work() as work:
        module_access = effective_modules(work.connection, u['id'] if u else None, project.id, metadata=proj)
    guest_link_only = not member and guest_authority(
        project.id, proj, session.get(guest_grant_key(project.id), '')) == 'link'
    local_overlay_allowed = _loopback_request() and bool(u) and member and module_access['dialogues']
    if u and not is_admin() and member:
        with current_app.extensions['scriptneko'].edit_work() as work:
            user_roles = work.edits.roles(u['id'], project.id)
    ai_chat_allowed=False
    if u and member and not guest_link_only:
        from scriptneko.services.edits import EditError
        try:
            current_app.extensions['scriptneko'].ai_assistant.authorize(u['id'],project.id)
            ai_chat_allowed=True
        except EditError:
            pass
    return render_template('editor.html',
                           folder=folder,
                           project_id=project.id,
                           target_locale=(proj or {}).get('target_locale', 'pl'),
                           source_locale=(proj or {}).get('source_locale', 'en'),
                           graphics_enabled=bool(module_access['graphics'] and u and member and not guest_link_only),
                           module_access=module_access,
                           project_name=proj.get('name', folder) if proj else folder,
                           username=u['username'] if u else 'Guest',
                           user_id=u['id'] if u else None,
                           user_role=u['role'] if u else 'guest',
                           is_admin=is_admin(),
                           is_logged_in=bool(u),
                           guest_link_only=guest_link_only,
                           user_roles=user_roles,
                           chat_enabled=module_access['chat'],
                           ai_chat_allowed=ai_chat_allowed,
                           can_download=_download_allowed(folder) and module_access['dialogues'],
                           can_download_output=bool(u) and member and _download_allowed(folder) and module_access['dialogues'],
                           presence_name=_presence_name(u),
                           server_python=sys.executable if local_overlay_allowed else '',
                           server_appdir=str(application_root()) if local_overlay_allowed else '',
                           server_datadir=str(current_app.extensions['scriptneko'].paths.root) if local_overlay_allowed else '',
                           local_overlay_allowed=local_overlay_allowed)


def _loopback_request():
    # cloudflared connects to Flask from loopback, so remote_addr alone would
    # incorrectly make an internet visitor look local. A genuine direct local
    # request has no proxy/client-IP forwarding headers.
    from http_security import direct_loopback
    return direct_loopback()


def _chat_allowed(project_id: str) -> bool:
    return current_app.extensions['scriptneko'].project_features.chat_enabled(project_id)


# ---------------------------------------------------------------------------
# Statistics HTML page; data is served by ProjectStatistics/v1.
# ---------------------------------------------------------------------------

@editor_bp.route('/<folder>/stats')
def stats_page(folder):
    import sqlite3
    try:
        runtime = current_app.extensions['scriptneko']
        project = page_project(folder)
        if project is None:
            raise EditError('not_found', 'Project not found')
        context = runtime.statistics.page_context(Actor(session.get('user_id')), project.id)
    except EditError as error:
        if error.code == 'forbidden' and not session.get('user_id'):
            return redirect(url_for('sessions_v1.login_page', next=login_destination()))
        status = {'forbidden': 403, 'not_found': 404}.get(error.code)
        if status and request.accept_mimetypes.best_match(['application/json', 'text/html']) == 'text/html':
            return render_template('@host/runtime/project-unavailable.html', status_code=status), status
        raise
    except sqlite3.Error:
        if request.accept_mimetypes.best_match(['application/json', 'text/html']) == 'text/html':
            return render_template('@host/runtime/project-unavailable.html', status_code=503), 503
        return 'Project database unavailable', 503
    return render_template('editor_stats.html', **context)
