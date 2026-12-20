"""HTTP access boundary for HTML views and explicitly authorized service adapters.

Guest access is limited to the editor. Installation/project administration and
billable batch translation require an administrator. URL resource wins over body.
"""
from flask import request, session, jsonify, redirect, url_for, current_app, render_template
from auth import is_admin
from scriptneko.adapters.http.project_page_context import editor_destination, page_project, login_destination

PUBLIC = {'sessions_v1.login', 'sessions_v1.logout', 'sessions_v1.read', 'sessions_v1.login_page', 'static', 'appearance.asset', 'appearance.uploaded_image', 'plugins.asset', 'operations_v1.health', 'localization_v1.read'}
SELF = {'index', 'my_projects'}
ADMIN = set()  # Reserved for explicitly registered test/host routes.
EDITOR_GATEWAYS = {'editor.guest_access_page'}
EDITOR_STATS = {'editor.stats_page'}


def denied(code=403, message='Access denied'):
    if code == 401 and request.endpoint in {'index', 'my_projects', 'editor.editor_page', 'translator_bp.translator_project'}:
        return redirect(url_for('sessions_v1.login_page', next=login_destination()))
    if (code == 403 and request.endpoint == 'editor.editor_page'
            and request.accept_mimetypes.best_match(['application/json', 'text/html']) == 'text/html'):
        return render_template('@host/runtime/project-unavailable.html', status_code=code), code
    return jsonify(success=False, error=message), code


def member_access(folder):
    project = page_project(folder)
    user_id = session.get('user_id')
    if not user_id:
        return False
    if is_admin():
        return True
    with current_app.extensions['scriptneko'].project_work() as work:
        return bool(project and work.projects.has_access(user_id, project.id))


def guard():
    endpoint = request.endpoint
    if endpoint is None or endpoint in PUBLIC:
        return None
    if getattr(current_app.view_functions.get(endpoint), '_access_policy', None) == 'installation-setup':
        return None  # The setup adapter requires direct loopback and a launcher-only capability.
    if getattr(current_app.view_functions.get(endpoint), '_access_policy', None) in {'local-device', 'mcp-protocol'}:
        return None  # The canonical adapter validates bearer credentials; never cookies.
    if request.blueprint == 'module_access_v1':
        if not getattr(current_app.view_functions.get(endpoint), '_access_policy', None):
            return denied(403, 'Endpoint has no access policy')
        return None if session.get('user_id') else denied(401, 'Not authenticated')
    if request.blueprint in {'mcp_consent_v1', 'mcp_account_v1'}:
        if not getattr(current_app.view_functions.get(endpoint), '_access_policy', None):
            return denied(403, 'Endpoint has no access policy')
        return None if session.get('user_id') else denied(401, 'Not authenticated')
    import editor_bp as editor
    if endpoint in EDITOR_GATEWAYS:
        # The access page and guest login establish their own project session.
        page_project((request.view_args or {})['folder'])
        return None
    if request.blueprint in {'review_documents_v1', 'guest_entry_v1', 'guest_link_v1', 'chat_v1', 'document_imports_v1', 'attachments_v1', 'speakers_v1', 'speaker_discovery_v1', 'character_portraits_v1', 'glossary_v1', 'translation_memory_v1', 'discussion_v1', 'tasks_v1', 'project_info_v1', 'project_covers_v1', 'review_discussion_v1', 'file_catalog_v1', 'project_exports_v1', 'guest_access_v1', 'project_features_v1', 'statistics_v1', 'file_groups_v1', 'file_workflow_v1', 'dialogue_queries_v1', 'entry_edits_v1', 'batch_edits_v1', 'review_edits_v1'}:
        # Service validates both current member authority and project guest stamp.
        return None if getattr(current_app.view_functions[endpoint], '_access_policy', None) else denied()
    if endpoint in EDITOR_STATS:
        # The HTML statistics route uses the same service policy as its API.
        page_project((request.view_args or {})['folder'])
        return None
    if request.blueprint == 'editor':
        # Only the HTML editor remains here; resource APIs authorize in services.
        # A new route cannot inherit project authority from its blueprint name.
        if endpoint != 'editor.editor_page' or not getattr(current_app.view_functions[endpoint], '_access_policy', None):
            return denied(403, 'Endpoint has no access policy')
        folder = (request.view_args or {}).get('folder')
        if not folder:
            return None if session.get('user_id') else denied(401, 'Not authenticated')
        project = page_project(folder)
        if not editor._check_access(folder):
            if editor._guest_edit_allowed(folder):
                return redirect(editor_destination(project, page='access'))
            return denied(403 if session.get('user_id') else 401)
        return None
    if request.blueprint in {'game_assets_v1', 'game_patches_v1', 'game_library_v1', 'game_launch_v1', 'local_graphic_editor_v1', 'project_graphics_v1', 'video_subtitles', 'native_graphic_previews_v1', 'graphic_uploads_v1', 'graphic_image_edits_v1', 'dialogue_tags_v1', 'ai_assistant_v1', 'character_gender_v1', 'support_diagnostics_v1', 'ai_team_v1', 'project_automation_v1', 'project_packages_v1', 'job_retention_v1', 'job_queries_v1', 'queue_controls_v1', 'job_controls_v1', 'translation_previews_v1', 'translation_diagnostics_v1', 'global_settings_v1', 'spelling_settings_v1', 'self_account_v1', 'recipes_v1', 'recipe_previews_v1', 'recipe_sources_v1', 'overlay_windows_v1', 'chat_account_v1', 'plugins', 'appearance', 'translator_bp', 'projects_v1', 'accounts_v1', 'dashboard_v1', 'operations_v1', 'device_connections_v1', 'dialogue_translation_v1', 'notifications_v1'}:
        # These blueprints have explicit action/role policies of their own.
        if not getattr(current_app.view_functions[endpoint], '_access_policy', None):
            return denied(403, 'Endpoint has no access policy')
        return None if session.get('user_id') else denied(401, 'Not authenticated')
    if not session.get('user_id'):
        return denied(401, 'Not authenticated')
    if endpoint in ADMIN:
        return None if is_admin() else denied()
    if endpoint in SELF:
        return None
    return denied(403, 'Endpoint has no access policy')


def install(app):
    # Resource adapters own their selectors and path validation. A global parser
    # must not infer project authority from arbitrary body/query field names.
    app.before_request(guard)
