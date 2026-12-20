"""Host-owned authorization and settings for trusted local extensions."""
import json
from io import BytesIO
from flask import Blueprint, jsonify, redirect, request, send_file, session, abort
from auth import admin_required, login_required, is_admin
from scriptneko.sdk import PluginError
from plugin_manager import log_failure
from werkzeug.exceptions import HTTPException
from scriptneko.services.plugin_administration import DEFAULT
from scriptneko.services.projects import ProjectError
from scriptneko.services.accounts import AccountError
from scriptneko.adapters.http.projects import project_error

def create_blueprint(*, manager, administration, actions, packages=None):
    """Bind plugin HTTP and template context to one application's registry."""
    plugin_bp = Blueprint('plugins', __name__, url_prefix='')

    @plugin_bp.before_request
    def guard_api():
        if request.path.startswith('/api/v1/') and not session.get('user_id'):
            return jsonify(success=False, error='Not authenticated'), 401
        if request.path.startswith('/api/v1/') and request.args and request.endpoint != 'plugins.game_profiles':
            raise ProjectError('invalid', 'Unsupported query')
        if request.method == 'POST':
            if request.headers.get('Sec-Fetch-Site') == 'cross-site':
                return jsonify(success=False, error='Cross-site request rejected'), 403
            multipart = request.endpoint == 'plugins.preview_package' and request.mimetype == 'multipart/form-data'
            if not request.is_json and not multipart:
                return jsonify(success=False, error='Expected application/json'), 415
            origin = request.headers.get('Origin')
            if origin and origin != request.host_url.rstrip('/'):
                return jsonify(success=False, error='Cross-origin request rejected'), 403
            if not multipart:
                try:
                    json.dumps(request.get_json(), allow_nan=False)
                except (ValueError, TypeError):
                    return jsonify(success=False, error='Expected valid finite JSON values'), 400

    def public_catalog():
        return [{'id': m['id'], 'name': m['name']} for m in manager.providers()]

    def identity():
        return (session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))

    def settings_snapshot():
        return administration.read(*identity())

    @plugin_bp.before_app_request
    def limit_settings_body():
        if request.endpoint in {'plugins.update_settings', 'plugins.set_default', 'plugins.action'}:
            request.max_content_length = 2 * 1024 * 1024
        elif request.endpoint == 'plugins.preview_package':
            request.max_content_length = 65 * 1024 * 1024
            # Werkzeug reads 64 KiB at a time and may retain part of a multipart boundary.
            request.max_form_memory_size = 128 * 1024
            request.max_form_parts = 2
        elif request.endpoint in {'plugins.repository_preview', 'plugins.repository_package', 'plugins.install_package', 'plugins.discard_package'}:
            request.max_content_length = 8192

    @plugin_bp.errorhandler(ProjectError)
    @plugin_bp.errorhandler(AccountError)
    def administration_error(error):
        return project_error(error)

    @plugin_bp.get('/plugins/')
    @admin_required
    def page():
        return redirect('/#plugins')

    @plugin_bp.get('/api/v1/settings/plugins')
    @admin_required
    def settings():
        return jsonify(settings_snapshot())

    def package_service():
        if packages is None:
            raise ProjectError('unavailable', 'Plugin package installation is unavailable')
        return packages

    @plugin_bp.post('/api/v1/settings/plugin-repositories/preview')
    @admin_required
    def repository_preview():
        return jsonify(package_service().repository(identity(), request.get_json()))

    @plugin_bp.post('/api/v1/settings/plugin-installations/preview')
    @admin_required
    def preview_package():
        service = package_service()
        service.authorize(identity())
        if (request.mimetype != 'multipart/form-data' or request.form or set(request.files) != {'file'}
                or len(request.files.getlist('file')) != 1 or not (request.files['file'].filename or '').lower().endswith('.zip')):
            raise ProjectError('invalid', 'Upload one plugin ZIP file')
        return jsonify(service.upload(identity(), request.files['file'].stream))

    @plugin_bp.post('/api/v1/settings/plugin-installations/from-repository')
    @admin_required
    def repository_package():
        return jsonify(package_service().package(identity(), request.get_json()))

    @plugin_bp.post('/api/v1/settings/plugin-installations')
    @admin_required
    def install_package():
        return jsonify(package_service().install(identity(), request.get_json()))

    @plugin_bp.post('/api/v1/settings/plugin-installations/discard')
    @admin_required
    def discard_package():
        service = package_service()
        service.authorize(identity())
        body = request.get_json()
        if type(body) is not dict or set(body) != {'preview_id'} or type(body['preview_id']) is not str:
            raise ProjectError('invalid', 'Expected preview_id')
        return jsonify(service.port.discard(identity()[0], body['preview_id']))

    @plugin_bp.get('/api/v1/settings/game-profiles')
    @admin_required
    def game_profiles():
        allowed = {'q', 'plugin_id', 'state', 'limit', 'offset'}
        if set(request.args) - allowed or any(len(request.args.getlist(key)) != 1 for key in request.args):
            raise ProjectError('invalid', 'Unsupported game profile catalog query')
        query = dict(q=request.args.get('q', ''), plugin_id=request.args.get('plugin_id', ''),
                     state=request.args.get('state', 'all'))
        for key, default in (('limit', 12), ('offset', 0)):
            raw = request.args.get(key)
            if raw is None:
                query[key] = default
            elif len(raw) > 10 or not raw.isascii() or not raw.isdecimal():
                raise ProjectError('invalid', 'Invalid game profile pagination')
            else:
                query[key] = int(raw)
        return jsonify(administration.profiles(identity(), query))

    @plugin_bp.get('/api/v1/settings/game-profiles/<profile_id>')
    @admin_required
    def game_profile(profile_id):
        return jsonify(administration.profile(identity(), profile_id))

    @plugin_bp.get('/api/v1/settings/game-profiles/<profile_id>/source.zip')
    @admin_required
    def game_profile_source(profile_id):
        payload, filename = administration.profile_source(identity(), profile_id)
        response = send_file(BytesIO(payload), as_attachment=True, download_name=filename,
                             mimetype='application/zip', max_age=0)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @plugin_bp.errorhandler(HTTPException)
    def api_error(error):
        if request.path.startswith('/api/v1/'):
            return jsonify(success=False, error=error.name), error.code
        return error

    def save_settings(resource):
        if request.args:
            raise ProjectError('invalid', 'Unsupported query')
        try:
            return jsonify(administration.update(identity(), resource, request.get_json()))
        except (ProjectError, AccountError, HTTPException):
            raise
        except (ValueError, PluginError) as error:
            raise ProjectError('invalid', str(error)) from error
        except Exception as error:
            log_failure('Plugin administration failed', resource, error)
            raise ProjectError('unavailable', 'Plugin settings unavailable; retry the same command') from error

    @plugin_bp.post('/api/v1/settings/plugins/<pid>')
    @admin_required
    def update_settings(pid):
        if pid not in manager.records:
            abort(404)
        return save_settings(pid)

    @plugin_bp.post('/api/v1/settings/translation-provider')
    @admin_required
    def set_default():
        return save_settings(DEFAULT)


    @plugin_bp.get('/api/v1/translation-providers')
    @login_required
    def catalog():
        return jsonify(actions.catalog(identity()))

    @plugin_bp.post('/api/v1/plugins/<pid>/actions/<action>')
    @plugin_bp.post('/api/v1/projects/<project_id>/plugins/<pid>/actions/<action>')
    @login_required
    def action(pid, action, project_id=None):
        try:
            result = actions.run(identity(), pid, action, request.get_json(), project_id)
            json.dumps(result, allow_nan=False)
            return jsonify(success=True, result=result)
        except (ProjectError, AccountError, HTTPException):
            raise
        except PluginError as exc:
            return jsonify(success=False, error=str(exc), code=exc.code,
                           current=getattr(exc, 'current', None), uncertain=exc.uncertain), 400
        except Exception as exc:
            log_failure('Plugin action failed', pid, exc)
            return jsonify(success=False, error=f'Plugin {pid} action failed', uncertain=True), 500


    @plugin_bp.get('/plugins/assets/<pid>/<path:name>')
    def asset(pid, name):
        # Assets are public code (like /static), never config or arbitrary plugin files.
        record = manager.records.get(pid)
        if not record or not manager.enabled(pid):
            abort(404)
        allowed = {name for assets in record['manifest'].get('ui', {}).values()
                   for kind in ('js', 'css') for name in assets.get(kind, [])}
        if name not in allowed:
            abort(404)
        try:
            return send_file(manager._file(record['path'], name))
        except ValueError:
            abort(404)

    def ui_catalog(surface):
        return [{'id': pid, 'assets': record['manifest'].get('ui', {}).get(surface, {}),
                 'actions': [{'id': a['id'], 'scope': a.get('scope', 'project')} for a in record['manifest'].get('actions', [])]}
                for pid, record in manager.records.items()
                if manager.enabled(pid) and 'ui' in record['manifest'].get('capabilities', [])
                and (record['manifest'].get('ui', {}).get(surface, {}).get('access') != 'admin' or is_admin())]

    @plugin_bp.app_context_processor
    def template_context():
        surface = 'editor' if request.path.startswith('/editor/') else 'translator' if request.path.startswith('/translator/') else 'dashboard'
        return {'plugin_providers': public_catalog(), 'plugin_default': manager.default_provider(),
                'plugin_ui': ui_catalog(surface), 'plugin_surface': surface,
                'enabled_plugin_ids': [pid for pid in manager.records if manager.enabled(pid)]}

    return plugin_bp
