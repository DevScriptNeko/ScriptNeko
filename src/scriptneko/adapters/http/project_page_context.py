"""Bind an HTML navigation to one project, before policy checks or redirects.

The folder is a readable location. Generated links also carry the captured
project ID so retiring or replacing that location cannot change their owner.
"""
from urllib.parse import quote, urlencode
import sqlite3

from flask import abort, current_app, g, request
from scriptneko.services.projects import ProjectError


def page_project(folder):
    identities = request.args.getlist('project_id')
    if len(identities) > 1 or (identities and (
            not identities[0] or len(identities[0]) > 128)):
        abort(400)
    identity = identities[0] if identities else None
    key = (folder, identity)
    current_request = request._get_current_object()
    cached = getattr(g, 'scriptneko_page_project', None)
    if cached is not None and cached[0] is current_request and cached[1] == key:
        return cached[2]
    try:
        with current_app.extensions['scriptneko'].project_work() as work:
            project = work.projects.get(identity) if identity else work.projects.at_location(folder)
    except sqlite3.Error as error:
        raise ProjectError('unavailable', 'Project data unavailable') from error
    if identity and (project is None or project.folder != folder):
        abort(404)
    g.scriptneko_page_project = (current_request, key, project)
    return project


def editor_destination(project, *, page='editor'):
    # Carry only known editor selectors through login/password entry. Never
    # copy arbitrary query fields into a return URL or accept another owner.
    values = {'project_id': project.id}
    for name in ('file', 'entry', 'task', 'overlay', 'standalone_overlay'):
        value = request.args.get(name)
        if value is not None:
            values[name] = value
    suffix = {'editor': '/', 'access': '/access', 'statistics': '/stats'}[page]
    return '/editor/' + quote(project.folder, safe='') + suffix + '?' + urlencode(values)


def login_destination():
    cached = getattr(g, 'scriptneko_page_project', None)
    if (request.endpoint in {'editor.editor_page', 'editor.stats_page'} and cached is not None
            and cached[0] is request._get_current_object() and cached[2] is not None):
        return editor_destination(cached[2], page='statistics' if request.endpoint == 'editor.stats_page' else 'editor')
    return request.full_path.removesuffix('?')
