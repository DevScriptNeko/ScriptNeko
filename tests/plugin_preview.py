"""Loopback-only plugin UI fixture. In-memory config, no real translation calls."""
from pathlib import Path
import argparse
import sys
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flask import Blueprint, Flask, abort, render_template, jsonify, session, request
import plugin_web
import appearance
from appearance_admin_helpers import administration as appearance_administration
from plugin_manager import PluginManager
from test_plugins import MemoryConfig
from plugin_admin_helpers import action_services, administration
from mobile_preview import CONTEXT, BASE, DIALOGUES
from scriptneko.localization import Localizations
from scriptneko.adapters.http.localization import install as install_localization

ROOT = Path(__file__).resolve().parents[1]
config = MemoryConfig(SECRET_KEY='fixture-config-key', PLUGINS={'example_quality': {'enabled': True}})
manager = PluginManager(config_getter=lambda: config)
registry = appearance.AppearanceRegistry()
app = Flask(__name__, static_folder=None, template_folder=None)
appearance.install(app, registry=registry, config=config, administration=appearance_administration(registry, config))
localizations = Localizations(ROOT / 'locales', plugins=manager)
app.extensions['scriptneko'] = SimpleNamespace(localization=localizations, error_logger=app.logger)
install_localization(app, localizations)
from http_security import csrf_token
app.jinja_env.globals['csrf_token'] = csrf_token
app.secret_key = 'isolated-local-test-only'
app.register_blueprint(plugin_web.create_blueprint(manager=manager, administration=administration(manager, config), actions=action_services(manager)))


@app.before_request
def fixture_user():
    session['user_id'] = 1
    session['user_role'] = 'admin'


@app.get('/')
def dashboard():
    # The home template must not receive a project scope merely because the
    # same isolated fixture also serves an editor page.
    return render_template('index.html', **{key:value for key,value in CONTEXT.items()
                                          if key not in {'folder','project_id','project_name'}})


@app.get('/__fixture_health')
def fixture_health():
    return jsonify(fixture='scriptneko-isolated-ui', production=False)


editor_pages = Blueprint('editor', __name__)


@editor_pages.get('/editor/<folder>/')
def editor_page(folder):
    if folder != CONTEXT['folder']:
        abort(404)
    return render_template('editor.html', **CONTEXT)


@editor_pages.get('/editor/<folder>/stats/')
def stats_page(folder):
    if folder != CONTEXT['folder']:
        abort(404)
    return render_template('editor_stats.html', **CONTEXT)


app.register_blueprint(editor_pages)


@app.get('/translator/MobileTest/')
def translator():
    return render_template('translator.html', **CONTEXT, project_engine='deepseek', project_templates=[], project_template='', project_status='active')


@app.route('/editor/MobileTest/api/<path:name>', methods=['GET', 'POST'])
@app.route('/api/v1/projects/mobile-fixture/<path:name>',methods=['GET','PATCH','POST','DELETE'])
def fixture_api(name):
    # Never forwards requests to providers or production endpoints.
    if request.method=='PATCH' and '/entries/' in name:
        data=request.get_json();row=next(row for row in DIALOGUES if row['id']==int(name.rsplit('/',1)[-1]))
        row.update(data['changes']);row['revision']+=1
        return jsonify(success=True,entries=[row],operation_id=data['operation_id'])
    if name.endswith('/entries'):
        offset, limit = int(request.args.get('offset', 0)), int(request.args.get('limit', 500))
        return jsonify(success=True, project_id='mobile-fixture', dialogues=DIALOGUES[offset:offset+limit],
                       total=len(DIALOGUES), offset=offset, limit=limit, snapshot='a'*64,
                       next_offset=offset+limit if offset+limit<len(DIALOGUES) else None)
    if name == 'local-devices/credentials':
        from scriptneko.sdk.local_device import luna_source
        return jsonify(success=True, token='synthetic-device-credential',
            hook_client=luna_source('http://127.0.0.1:20135', 'b' * 32, 'synthetic-device-credential'))
    return jsonify(BASE)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=20135)
    args = parser.parse_args()
    app.run(host='127.0.0.1', port=args.port, debug=False, use_reloader=False)
