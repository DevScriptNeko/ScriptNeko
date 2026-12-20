"""Fresh full application per test. Importing this fixture creates no resources."""
from fixture_data import fixture_project_id
from fixture_data import insert_entry
from contextlib import contextmanager
from pathlib import Path
import json
import re
import tempfile
import unittest
from unittest.mock import patch
from flask.testing import FlaskClient
from werkzeug.local import LocalProxy
from scriptneko import create_app
from fixture_data import current_runtime
import config
from fixture_data import FixtureData
from http_security import session_stamp
from scriptneko.sdk import TranslationResponse, PluginError

ROOT = Path(__file__).resolve().parents[1]
application = LocalProxy(current_runtime)
TMP = LocalProxy(lambda: current_runtime().paths.root)


class BrowserClient(FlaskClient):
    """Mirror the same-origin host client's CSRF header; never disables validation."""
    def open(self, *args, **kwargs):
        if kwargs.get('method', 'GET').upper() in {'POST', 'PUT', 'PATCH', 'DELETE'}:
            headers = dict(kwargs.pop('headers', {}) or {})
            if 'X-CSRF-Token' not in headers:
                with self.session_transaction() as session:
                    session.setdefault('csrf_token', 'fixture-csrf-token')
                    headers['X-CSRF-Token'] = session['csrf_token']
            kwargs['headers'] = headers
        return super().open(*args, **kwargs)


def seed_session(user):
    """Synthetic fixture setup only; production always verifies credentials."""
    import secrets, time
    from scriptneko.services.sessions import digest, LIFETIME
    token=secrets.token_urlsafe(32)
    with current_runtime().sessions.work(write=True) as work:
        work.sessions.create(digest(token),user['id'],session_stamp(user),digest(secrets.token_urlsafe(32)),time.time()+LIFETIME)
        work.commit()
    return dict(user_id=user['id'],user_role=user['role'],username=user['username'],
                auth_stamp=session_stamp(user),auth_session=token,csrf_token='fixture-csrf-token')


def credential_user(user_id):
    """Private credential read for disposable fixtures, never a production API."""
    from scriptneko.adapters.persistence.self_account import CredentialsUnitOfWork
    with CredentialsUnitOfWork(current_runtime().paths.database) as work:
        return work.credentials.get(user_id)


def project_member(user_id, folder):
    """Inspect membership in the current disposable application's repository."""
    with current_runtime().project_work() as work:
        project = work.projects.at_location(folder)
        return project is not None and work.projects.has_access(user_id, project.id)


def stored_entry(entry_id):
    """Inspect persisted edits using the same projection as the editing service."""
    with current_runtime().edit_work() as work:
        return work.edits.entry(entry_id)


def data():
    """Disposable data bound to the currently selected fixture application."""
    return FixtureData(current_runtime().paths.database)


def verify_credentials(username, password):
    return data().verify_password(username, password)


def authenticate(client, admin=True):
    with client.application.app_context():
        user = credential_user(1 if admin else 2)
        credentials = seed_session(user)
    with client.session_transaction() as session:
        session.clear()
        session.update(credentials)


def review_edit_url(folder, entry_id):
    return entry_edit_url(folder, entry_id).rsplit('/entries/', 1)[0] + '/review-edits'


def discussion_url(folder, entry_id=None, resource='comments'):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    base = '/api/v1/projects/' + project['id']
    return base + (f'/entries/{entry_id}/{resource}' if entry_id is not None else '/activity')


def project_id(folder='Fixture'):
    return current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))['id']


def document(folder, file_key):
    """Register a known fixture document explicitly; production commands use IDs."""
    return data().document(folder, file_key)


def chat_url(folder='Fixture', path=''):
    return '/api/v1/projects/' + project_id(folder) + '/chat' + path


def document_import_url(folder='Fixture', plan_id=None):
    base = '/api/v1/projects/' + project_id(folder) + '/import-plans'
    return base + (f'/{plan_id}/apply' if plan_id else '')


def attachments_url(folder, entry_id, attachment_id=None):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    base = f"/api/v1/projects/{project['id']}/entries/{entry_id}/attachments"
    return base + (f"/{attachment_id}" if attachment_id is not None else "")


def file_catalog_url(folder):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    return '/api/v1/projects/' + project['id'] + '/files'


def guest_entry_url(folder='Fixture'):
    return '/api/v1/projects/' + project_id(folder) + '/guest-session'


def password_guest_stamp(folder='Fixture'):
    """Seed disposable guests using the production grant contract, never old cookies."""
    from scriptneko.services.guest_policy import password_stamp
    with current_runtime().project_work() as work:
        project = work.projects.at_location(folder)
        return password_stamp(project.id, project.metadata)


def guest_access_url(folder):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    return '/api/v1/projects/' + project['id'] + '/guest-access'


def set_guest_policy(folder, **changes):
    from scriptneko.services.edits import Actor
    runtime = current_runtime()
    project = runtime.projects.get(1, fixture_project_id(runtime, folder))['id']
    before = runtime.guest_access.read(Actor(1), project)
    fields = ('allow_guest_edit', 'download_allow_user', 'download_allow_guest', 'revision')
    return runtime.guest_access.update(Actor(1), project, {key:before[key] for key in fields} | changes)


def patch_guest_policy(client, folder, **changes):
    before = client.get(guest_access_url(folder)).json
    fields = ('allow_guest_edit', 'download_allow_user', 'download_allow_guest', 'revision')
    return client.patch(guest_access_url(folder), json={key:before[key] for key in fields} | changes)


def project_features_url(folder):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    return '/api/v1/projects/' + project['id'] + '/features'


def set_project_features(folder, **changes):
    from scriptneko.services.edits import Actor
    runtime = current_runtime()
    project = runtime.projects.get(1, fixture_project_id(runtime, folder))['id']
    before = runtime.project_features.read(Actor(1), project)
    fields = ('allow_chat', 'allow_user_uploads', 'stats_public', 'allow_graphics', 'revision')
    return runtime.project_features.update(Actor(1), project, {key:before[key] for key in fields} | changes)


def patch_project_features(client, folder, **changes):
    before = client.get(project_features_url(folder)).json
    fields = ('allow_chat', 'allow_user_uploads', 'stats_public', 'allow_graphics', 'revision')
    return client.patch(project_features_url(folder), json={key:before[key] for key in fields} | changes)


def batch_url(folder, kind='replace', action='preview'):
    project=current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))['id']
    return f'/api/v1/projects/{project}/batch-edits/{kind}/{action}'


def batch_preview(client, folder, kind='replace', **values):
    body=dict(find_text='Hello',replace_with_text='New',case_sensitive=False,whole_word=False,use_regex=False) if kind=='replace' else dict(only_empty=True)
    return client.post(batch_url(folder,kind),json=body|values)


def entry_edit_url(folder, entry_id):
    runtime=current_runtime()
    with runtime.edit_work() as work: entry=work.edits.entry(entry_id)
    project=runtime.projects.get(1, fixture_project_id(runtime, folder))['id']
    return f"/api/v1/projects/{project}/documents/{entry['document_id']}/entries/{entry_id}"


def native_edit_url(folder, entry_id):
    return entry_edit_url(folder,entry_id).replace('/api/v1/projects/','/api/v1/local-device/projects/')


def device_connection_url(folder='Fixture', resource='credentials'):
    project=current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))['id']
    return f'/api/v1/projects/{project}/local-devices/{resource}'


def dialogue_translation_url(folder='Fixture'):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))['id']
    return f'/api/v1/projects/{project}/translation-suggestions'


def hook_translate_url(folder='Fixture'):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    return '/api/v1/local-device/projects/' + project['id'] + '/hook/translate'


def native_read_url(folder, resource='state'):
    project=current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))['id']
    return f'/api/v1/local-device/projects/{project}/native/{resource}'


def patch_native(client, folder, values, **options):
    body={key:values[key] for key in ('expected_revision','operation_id') if key in values}
    if 'content' in values:body['target_text']=values['content']
    headers={'X-ScriptNeko-Device-API':'2'} | options.pop('headers',{})
    return client.patch(native_edit_url(folder,values['id']),json=body,headers=headers,**options)


def patch_entry(client, folder, values, **options):
    """Fixture shorthand for a single translation; sends only the v1 contract."""
    body={key:values[key] for key in ('expected_revision','operation_id') if key in values}
    body['changes']={'target_text':values['content']} if 'content' in values else values.get('changes',{})
    return client.patch(entry_edit_url(folder,values.get('id',1)),json=body,**options)


def dialogue_query_url(folder, kind='search', file_key=None):
    runtime = current_runtime()
    project = runtime.projects.get(1, fixture_project_id(runtime, folder))['id']
    base = '/api/v1/projects/' + project
    if kind == 'entries':
        with runtime.project_work() as work:
            row = work.connection.execute('SELECT id FROM documents WHERE project_id=? AND file_key=?', (project, file_key)).fetchone()
        return base + '/documents/' + row['id'] + '/entries'
    return base + '/dialogue-' + kind


def statistics_url(folder, view='summary'):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    return '/api/v1/projects/' + project['id'] + '/statistics/' + view


def export_url(folder, kind='edited'):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    return '/api/v1/projects/' + project['id'] + '/exports/' + kind


def project_info_url(folder):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    return '/api/v1/projects/' + project['id'] + '/info'


def tasks_url(folder, task_id=None):
    project = current_runtime().projects.get(1, fixture_project_id(current_runtime(), folder))
    base = '/api/v1/projects/' + project['id'] + '/tasks'
    return base + (f'/{task_id}' if task_id is not None else '')


def project_member_url(client, folder, user_id):
    """Resolve a fixture folder through the public, paginated Projects API."""
    offset = 0
    while True:
        response = client.get(f'/api/v1/projects?limit=100&offset={offset}')
        if response.status_code != 200:
            raise AssertionError(response.status_code)
        page = response.json
        for project in page['items']:
            if project['folder'] == folder:
                return f"/api/v1/projects/{project['id']}/members/{user_id}"
        offset += len(page['items'])
        if not page['items'] or offset >= page['total']:
            raise AssertionError(f'Missing fixture project: {folder}')


@contextmanager
def application_fixture(*, plugin_root=None, appearance_root=None):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        (root / 'projects/Fixture').mkdir(parents=True)
        (root / 'game_templates').mkdir()
        (root / 'config.json').write_text(json.dumps({'SECRET_KEY':'fixture-only-secret',
            'DEEPSEEK_API_KEY':['legacy-test-key']}))
        (root / 'projects.json').write_text(json.dumps({'projects':[{'name':'Fixture','folder':'Fixture',
            'engine':'deepseek','templates':['fixture']}]}))
        (root / 'game_templates/fixture.json').write_text(json.dumps({'schema_version': 2, 'name':'fixture','description':'Offline test',
            'file_extension':'.json','template_type':'json','config':{'mapping': {
                'records': ['entries', {'each': True}],
                'id': {'mode': 'field', 'value': {'pointer': '/id'}},
                'sources': [{'pointer': '/text'}]}}}))
        app = create_app(root, environ={}, testing=True, plugin_root=plugin_root, appearance_root=appearance_root)
        app.test_client_class = BrowserClient
        runtime = app.extensions['scriptneko']
        try:
            with runtime.context():
                data().user('fixture-admin', 'fixture-only-password', 'admin', created_by=None)
                data().user('fixture-member', 'fixture-only-member-password', 'translator', created_by=None)
                yield app
        finally:
            runtime.close()


class AppTestCase(unittest.TestCase):
    def _callSetUp(self):
        # Subclasses define setUp without calling super. Enter here so unittest
        # reports startup failures against this case and always runs cleanups.
        self.enterContext(application_fixture())
        super()._callSetUp()


class AppTests(AppTestCase):
    def setUp(self):
        self.client = application.app.test_client()
        authenticate(self.client)

    def test_member_page_paginates_past_drafts_without_exposing_unassigned_projects(self):
        with application.project_work(write=True) as work:
            for index in range(102):
                folder = f'Page-{index:03}'
                project = work.projects.create({'folder': folder, 'name': folder, 'templates': [],
                                                'status': 'draft' if index < 100 else 'active'})
                work.projects.grant(project.id, 2, 1)
            work.projects.create({'folder': 'Private', 'name': 'Private', 'status': 'active', 'templates': []})
            work.commit()
        member = application.app.test_client()
        authenticate(member, admin=False)
        with patch('scriptneko.adapters.http.pages.render_template', return_value='member projects') as render:
            response = member.get('/my-projects')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(render.call_args.args, ('my_projects.html',))
        self.assertEqual([p['folder'] for p in render.call_args.kwargs['projects']], ['Page-100', 'Page-101'])
        self.assertEqual(render.call_args.kwargs['username'], 'fixture-member')

    def test_dashboard_and_member_pages_redirect_by_verified_identity(self):
        anonymous = application.app.test_client()
        for url in ('/', '/my-projects'):
            response = anonymous.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn('/login', response.location)
        self.assertEqual(self.client.get('/my-projects').location, '/')
        member = application.app.test_client()
        authenticate(member, admin=False)
        with member.session_transaction() as cookie:
            cookie['user_role'] = 'admin'
        self.assertEqual(member.get('/').location, '/my-projects')

    def test_login_challenge_precedes_password_verification(self):
        client = application.app.test_client()
        with patch.object(application.sessions, 'challenges', return_value=False), patch.object(application.sessions, 'verify_password') as verify:
            response = client.post('/api/v1/session/login', json={'username': 'fixture-admin', 'password': 'fixture-only-password', 'challenges':{}})
            self.assertEqual(response.status_code,403)
            self.assertIn('Verification failed', response.json['error'])
            verify.assert_not_called()

    def test_editor_public_link_requires_quick_tunnel_plugin(self):
        original_enabled = application.plugins.enabled
        for enabled in (True, False):
            with patch.object(application.plugins, 'enabled', side_effect=lambda pid, config=None: enabled if pid == 'cloudflare_quick_tunnel' else original_enabled(pid, config)):
                response = self.client.get('/editor/Fixture/')
                html = response.get_data(as_text=True)
                self.assertEqual('id="editor-public-link-section"' in html, enabled)
                self.assertNotIn('/admin/tunnel/', html)

    def test_guest_challenge_precedes_password_verification(self):
        set_guest_policy('Fixture', password='fixture-password')
        with patch.object(application.plugins,'verify_challenges',return_value=False), patch.object(application.guest_entry,'check_password') as verify:
            response=self.client.post(guest_entry_url(),json={'password':'fixture','challenge_tokens':{}})
            self.assertIn('Captcha verification failed',response.json['error'])
            verify.assert_not_called()

    def test_pages_dynamic_providers_and_inline_syntax(self):
        import subprocess
        for url in ('/', '/translator/Fixture/', '/editor/Fixture/', '/plugins/'):
            response = self.client.get(url, follow_redirects=True)
            self.assertEqual(response.status_code, 200, url)
            html = response.get_data(as_text=True)
            if url != '/plugins/':
                self.assertIn('scriptneko-plugin-bootstrap', html)
                self.assertIn('OpenAI / ChatGPT', html)
            scripts = re.findall(r'<script([^>]*)>(.*?)</script>', html, re.S)
            inline = '\n;\n'.join(body for attrs, body in scripts if 'application/json' not in attrs)
            script = TMP / 'inline.js'; script.write_text(inline, encoding='utf-8')
            checked = subprocess.run(['node', '--check', str(script)], capture_output=True, text=True)
            self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_editor_uses_selected_plugin(self):
        with patch.object(application.plugins, 'generate', return_value=TranslationResponse('editor_line::Wynik')) as generate:
            response = self.client.post(dialogue_translation_url(), json={'source':'Hello', 'provider':'gemini'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['translated'], 'Wynik')
            self.assertEqual(generate.call_args.args[0], 'gemini')
            self.assertEqual(generate.call_args.args[1].surface, 'editor')

    def test_editor_project_provider_default_and_no_fallback(self):
        with patch.object(application.plugins, 'generate', return_value=TranslationResponse('editor_line::Wynik')) as generate:
            self.client.post(dialogue_translation_url(), json={'source':'Hello'})
            self.assertEqual(generate.call_args.args[0], 'deepseek')
        response = self.client.post(dialogue_translation_url(), json={'source':'Hello','provider':'missing'})
        self.assertEqual(response.status_code, 400)
        self.assertIn('enabled translation provider', response.json['error'])

    def test_config_endpoint_does_not_leak_keys(self):
        data = self.client.get('/api/v1/settings/global').json['values']
        self.assertNotIn('DEEPSEEK_API_KEY', data)
        self.assertNotIn('PLUGINS', data)
        self.assertNotIn('legacy-test-key', json.dumps(data))
        self.assertEqual(self.client.patch('/api/v1/settings/global', json={'PLUGINS':{}}).status_code, 400)

    def test_actions_check_project_and_role(self):
        application.config.update({'PLUGINS':{'example_quality':{'enabled':True}}})
        response = self.client.post(f'/api/v1/projects/{project_id()}/plugins/example_quality/actions/inspect', json={'payload':{'text':'[tag]'}})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['result']['tags'], {'[tag]':1})
        self.assertEqual(self.client.post('/api/v1/projects/' + '0'*32 + '/plugins/example_quality/actions/inspect', json={'payload':{}}).status_code, 404)
        authenticate(self.client, admin=False)
        # No grant to Fixture for this non-admin session.
        self.assertEqual(self.client.post(f'/api/v1/projects/{project_id()}/plugins/example_quality/actions/inspect', json={'payload':{}}).status_code, 403)
        self.assertEqual(self.client.post(f'/api/v1/projects/{project_id()}/translation-previews', json={}).status_code, 403)
        url = f'/api/v1/projects/{project_id()}/plugins/example_quality/actions/inspect'
        body = {'payload': {}}
        data().grant(2, 'Fixture', 1)
        self.assertEqual(self.client.post(url, json=body).status_code, 200)
        data().revoke(2, 'Fixture')
        set_guest_policy('Fixture', allow_guest_edit=True)
        self.assertEqual(self.client.get('/editor/Fixture/').status_code, 200)
        self.assertEqual(self.client.post(url, json=body).status_code, 403)


    def test_save_hook_veto_precedes_db_write(self):
        with data().connection() as conn:
            insert_entry(conn, 'Fixture', 'file', id=99, unit_id='1', source_text='Hello')
        with patch.object(application.plugins, 'emit', side_effect=PluginError('veto')):
            response = patch_entry(self.client, 'Fixture', {'id':99,'content':'test', 'expected_revision':0, 'operation_id':'fixture-veto-operation'})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json['error'], 'veto')
            self.assertIsNone(stored_entry(99)['target_text'])



if __name__ == '__main__':
    unittest.main(verbosity=2)
