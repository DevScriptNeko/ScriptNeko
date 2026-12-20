from flask import Blueprint, render_template, abort, current_app
from auth import login_required, is_admin, current_user

translator_bp = Blueprint('translator_bp', __name__, url_prefix='/translator')

@translator_bp.route('/<folder>/')
@translator_bp.route('/<folder>')
@login_required
def translator_project(folder):
    u = current_user()
    if not u:
        abort(403)

    # Moduł tłumaczeń AI dostępny tylko dla adminów
    admin = is_admin()
    if not admin:
        abort(403)

    runtime = current_app.extensions['scriptneko']
    tm = runtime.templates
    with runtime.project_work() as work:
        saved = work.projects.at_location(folder)
    if not saved:
        abort(404)
    project = saved.metadata | {'id': saved.id}
    return render_template('translator.html',
        project_id=saved.id,
        folder=folder,
        project_name=project.get('name', folder),
        project_engine=project.get('engine', runtime.plugins.default_provider()),
        project_template=(tm.get_project_template_names(project) or [''])[0],
        project_templates=tm.get_project_template_names(project),
        project_status=project.get('status', 'active'),
        username=u['username'],
        user_role=u['role'],
        is_admin=admin,
    )
