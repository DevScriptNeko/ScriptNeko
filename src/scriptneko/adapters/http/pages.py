"""Dashboard and member pages backed by the current project service.

The factory installs session verification and access_policy before these views.
Page rendering uses the verified request identity, never raw cookie authority.
"""
from flask import g, render_template, redirect, request, url_for


def install(app, *, dashboard):
    def index():
        user = g.get('auth_user')
        if not user:
            return redirect(url_for('sessions_v1.login_page', next=request.path))
        if user['role'] != 'admin':
            return redirect(url_for('my_projects'))
        return render_template('index.html', username=user['username'], user_role=user['role'])

    def my_projects():
        user = g.get('auth_user')
        if not user:
            return redirect(url_for('sessions_v1.login_page', next=request.path))
        if user['role'] == 'admin':
            return redirect(url_for('index'))
        projection = dashboard.snapshot(user['id'])
        visible = [project for project in projection['projects'].values() if project['status'] != 'draft']
        return render_template('my_projects.html', projects=visible, username=user['username'], user_role=user['role'])

    # Preserve endpoint names used by themes, redirects and the access boundary.
    app.add_url_rule('/', endpoint='index', view_func=index)
    app.add_url_rule('/my-projects', endpoint='my_projects', view_func=my_projects)
