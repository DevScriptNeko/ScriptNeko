"""Third-party author contract, failure isolation and concurrent service tests."""
from plugin_admin_helpers import post_settings
import copy
import json
import sys
import threading
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4
import test_plugins as fixtures
from test_plugins import MemoryConfig
from scriptneko.sdk import PluginContext, PluginError, TranslationRequest, TranslationResponse
from plugin_manager import PluginManager
from plugin_manifest import validate_manifest


class ContractTests(unittest.TestCase):
    setUp = fixtures.RegistryTests.setUp
    plugin = fixtures.RegistryTests.plugin

    def test_api_one_is_rejected_before_plugin_code_runs(self):
        folder=self.plugin()
        path=folder/'plugin.json'
        manifest=json.loads(path.read_text())
        manifest['api_version']=1
        path.write_text(json.dumps(manifest))
        (folder/'plugin.py').write_text('raise AssertionError("obsolete entrypoint executed")')
        with self.assertRaisesRegex(ValueError,'migrate.*API 2'):
            validate_manifest(manifest)
        self.assertNotIn('fixture',PluginManager(self.root).records)

    def test_enrichment_and_wizard_context_ui_require_sdk_2_1(self):
        folder = self.plugin()
        base = json.loads((folder / 'plugin.json').read_text())
        variants = [base | {'services': [service]} for service in
                    ('project.read', 'enrichment.prepare', 'enrichment.apply')]
        variants.append(base | {'capabilities': ['ui'], 'ui': {'dashboard': {
            'js': ['panel.js'], 'slots': ['wizard.context'], 'access': 'admin'}}})
        for manifest in variants:
            with self.subTest(manifest=manifest):
                for minimum in (None, '2.0.0'):
                    old = copy.deepcopy(manifest)
                    if minimum is None:
                        old.pop('min_sdk', None)
                    else:
                        old['min_sdk'] = minimum
                    with self.assertRaisesRegex(ValueError, 'min_sdk 2.1.0'):
                        validate_manifest(old)
                validate_manifest(manifest | {'min_sdk': '2.1.0'})

    def test_schema_rejects_invalid_types_duplicates_and_capabilities(self):
        folder = self.plugin()
        valid = json.loads((folder / 'plugin.json').read_text())
        invalid = [dict(priority='first'), dict(api_version=True), dict(enabled_by_default=1),
                   dict(settings={'test': {'type': 'integer', 'default': 'wrong'}}),
                   dict(settings={'test': {'type': 'number', 'min': 5, 'max': 2}}),
                   dict(actions=[{'id':'run','access':'admin','scope':'global'}]),
                   dict(ui={'editor':{'js':['panel.js']}}), dict(status_action='absent'),
                   dict(capabilities=['actions'], actions=[{'id':'run','access':'admin'}]*2),
                   dict(settings={'test': {'type':'string','defualt':'typo'}})]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_manifest(valid | value)

    def test_oversized_numeric_values_and_bounds_are_validation_errors(self):
        field = {'type': 'number', 'default': 0, 'max': 2}
        self.plugin(settings={'temperature': field})
        manager = PluginManager(self.root)
        self.addCleanup(manager.shutdown)
        with self.assertRaisesRegex(ValueError, 'outside allowed range'):
            manager.validate_settings('fixture', {'temperature': 10**350})
        manifest = manager.records['fixture']['manifest']
        with self.assertRaisesRegex(ValueError, 'bounds must be finite'):
            validate_manifest(manifest | {'settings': {'temperature': field | {'max': 10**350}}})

    def test_wizard_start_slot_requires_sdk_2_2_and_dashboard(self):
        folder = self.plugin()
        base = json.loads((folder / 'plugin.json').read_text())
        manifest = base | {'capabilities': ['ui'], 'ui': {'dashboard': {
            'js': ['panel.js'], 'slots': ['wizard.start'], 'access': 'admin'}}}
        for minimum in (None, '2.0.0', '2.1.0'):
            with self.subTest(minimum=minimum):
                older = manifest if minimum is None else manifest | {'min_sdk': minimum}
                with self.assertRaisesRegex(ValueError, 'min_sdk 2.2.0'):
                    validate_manifest(older)
        validate_manifest(manifest | {'min_sdk': '2.2.0'})
        for surface in ('editor', 'translator'):
            invalid = manifest | {'min_sdk': '2.2.0', 'ui': {surface: manifest['ui']['dashboard']}}
            with self.subTest(surface=surface), self.assertRaisesRegex(ValueError, 'only available on dashboard'):
                validate_manifest(invalid)

    def test_character_import_slot_requires_sdk_2_3_and_project_surface(self):
        folder = self.plugin()
        base = json.loads((folder / 'plugin.json').read_text())
        assets = {'js': ['panel.js'], 'slots': ['characters.import'], 'access': 'admin'}
        for surface in ('editor', 'translator'):
            manifest = base | {'capabilities': ['ui'], 'ui': {surface: assets}}
            for minimum in (None, '2.0.0', '2.1.0', '2.2.0'):
                older = manifest if minimum is None else manifest | {'min_sdk': minimum}
                with self.subTest(surface=surface, minimum=minimum), self.assertRaisesRegex(ValueError, 'min_sdk 2.3.0'):
                    validate_manifest(older)
            validate_manifest(manifest | {'min_sdk': '2.3.0'})
        with self.assertRaisesRegex(ValueError, 'only available on editor and translator'):
            validate_manifest(base | {'capabilities': ['ui'], 'min_sdk': '2.3.0', 'ui': {'dashboard': assets}})

    def test_wizard_enrichment_slot_requires_sdk_2_18_and_dashboard(self):
        folder = self.plugin()
        base = json.loads((folder / 'plugin.json').read_text())
        assets = {'js': ['panel.js'], 'slots': ['wizard.enrichment'], 'access': 'admin'}
        manifest = base | {'capabilities': ['ui'], 'ui': {'dashboard': assets}}
        for minimum in (None, '2.0.0', '2.2.0', '2.17.0'):
            with self.subTest(minimum=minimum):
                older = manifest if minimum is None else manifest | {'min_sdk': minimum}
                with self.assertRaisesRegex(ValueError, 'min_sdk 2.18.0'):
                    validate_manifest(older)
        validate_manifest(manifest | {'min_sdk': '2.18.0'})
        for surface in ('editor', 'translator'):
            with self.subTest(surface=surface), self.assertRaisesRegex(ValueError, 'only available on dashboard'):
                validate_manifest(manifest | {'min_sdk': '2.18.0', 'ui': {surface: assets}})

    def test_removed_context_slot_is_rejected_before_loading_assets(self):
        folder = self.plugin()
        base = json.loads((folder / 'plugin.json').read_text())
        with self.assertRaisesRegex(ValueError, 'invalid enum'):
            validate_manifest(base | {'capabilities': ['ui'], 'min_sdk': '2.3.0', 'ui': {
                'editor': {'js': ['panel.js'], 'slots': ['settings.context'], 'access': 'admin'}}})

    def test_profile_catalog_requires_sdk_2_19_and_safe_declared_profile_path(self):
        folder = self.plugin()
        base = json.loads((folder / 'plugin.json').read_text())
        manifest = base | {'capabilities': ['game_profiles'], 'game_profiles': ['fixture:game'],
                           'game_profile_catalog': 'metadata/profiles.json'}
        for minimum in (None, '2.0.0', '2.18.0'):
            old = manifest if minimum is None else manifest | {'min_sdk': minimum}
            with self.subTest(minimum=minimum), self.assertRaisesRegex(ValueError, 'min_sdk 2.19.0'):
                validate_manifest(old)
        valid = manifest | {'min_sdk': '2.19.0'}
        validate_manifest(valid)
        for path in ('../escape.json', '/outside.json', 'C:/absolute.json', 'folder\\bad.json',
                     'folder//bad.json', 'folder/CON.json', 'folder/./bad.json', 'config.txt'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                validate_manifest(valid | {'game_profile_catalog': path})
        with self.assertRaisesRegex(ValueError, 'declared game_profiles'):
            validate_manifest(base | {'min_sdk': '2.19.0', 'game_profile_catalog': 'profiles.json'})

    def test_duplicate_json_fields_are_rejected(self):
        folder = self.plugin()
        path = folder / 'plugin.json'
        path.write_text(path.read_text().replace('"api_version": 2', '"api_version": 99, "api_version": 2'))
        registry = PluginManager(self.root)
        self.assertNotIn('fixture', registry.records)

    def test_settings_mutation_does_not_modify_live_or_snapshot_config(self):
        self.plugin(settings={'keys': {'type':'secret_list','default':[]}})
        config = {'PLUGINS': {'fixture': {'settings': {'keys':['private']}}}}
        registry = PluginManager(self.root, lambda: config)
        registry.settings('fixture')['keys'].clear()
        registry.settings('fixture', config)['keys'].append('new')
        self.assertEqual(config['PLUGINS']['fixture']['settings']['keys'], ['private'])

    def test_snapshot_cannot_reenable_disabled_provider(self):
        self.plugin()
        config = MemoryConfig()
        registry = PluginManager(self.root, lambda: config)
        snapshot = copy.deepcopy(config)
        config['PLUGINS'] = {'fixture': {'enabled': False}}
        with self.assertRaises(PluginError):
            registry.generate('fixture', TranslationRequest('', '', '', '', ''), snapshot)
        self.assertIsNone(registry.records['fixture']['context'])

    def test_setup_rollback_releases_resources_and_removes_modules(self):
        folder = self.plugin()
        (folder / 'plugin.py').write_text('from pathlib import Path\ndef setup(ctx):\n ctx.on_shutdown(lambda: Path(__file__).with_name("cleaned").touch())\n raise RuntimeError("PRIVATE")\n')
        registry = PluginManager(self.root)
        with self.assertRaises(PluginError): registry.load('fixture')
        self.assertTrue((folder / 'cleaned').exists())
        self.assertFalse(any(name.startswith(registry.namespace) for name in sys.modules))

    def test_same_plugin_id_in_different_managers_has_isolated_imports(self):
        folder = self.plugin()
        (folder / 'helper.py').write_text('value = "one"')
        (folder / 'plugin.py').write_text('from scriptneko.sdk import TranslationResponse\ndef generate(r,s):\n from .helper import value\n return TranslationResponse(value)\ndef setup(ctx):\n ctx.register_provider(generate)\n')
        first = PluginManager(self.root)
        first.load('fixture')
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            import shutil
            second_root = Path(tmp)
            shutil.copytree(folder, second_root / 'fixture')
            (second_root / 'fixture' / 'helper.py').write_text('value = "two"')
            second = PluginManager(second_root)
            req = TranslationRequest('', '', '', '', '')
            self.assertEqual(second.generate('fixture', req).text, 'two')
            self.assertEqual(first.generate('fixture', req).text, 'one')

    def test_async_callbacks_are_rejected_including_async_callable_objects(self):
        async def async_function(*_): pass
        class AsyncObject:
            async def __call__(self, *_): pass
        for callback in (async_function, AsyncObject(), partial(async_function)):
            for register in (lambda c: c.register_provider(callback), lambda c: c.on('editor.before_save',callback),
                             lambda c: c.register_action('run',callback), lambda c: c.validate_settings(callback),
                             lambda c: c.on_shutdown(callback), lambda c: c.register_challenge(callback,callback)):
                with self.assertRaises(ValueError): register(PluginContext('test'))

    def test_sync_wrapper_returning_coroutine_cannot_bypass_before_hook(self):
        folder = self.plugin(capabilities=['hooks'])
        (folder / 'plugin.py').write_text('async def validate(e,s):\n raise RuntimeError("veto")\ndef setup(ctx):\n ctx.on("editor.before_save",lambda e,s: validate(e,s))\n')
        registry = PluginManager(self.root)
        with self.assertRaises(PluginError): registry.emit('editor.before_save', {})

    def test_cleanup_failure_does_not_stop_other_plugins_or_leak_secrets(self):
        for pid in ('first', 'second'): self.plugin(pid)
        registry = PluginManager(self.root)
        registry.load('first').shutdown = Mock(side_effect=RuntimeError('PRIVATE'))
        other = registry.load('second').shutdown = Mock()
        with self.assertLogs('plugin_manager') as logs:
            warnings = registry.shutdown()
        other.assert_called_once()
        self.assertEqual(len(warnings), 1)
        self.assertNotIn('PRIVATE', str(warnings) + str(logs.output))

    def test_observer_failure_does_not_skip_later_callbacks(self):
        folder = self.plugin(capabilities=['hooks'])
        (folder / 'plugin.py').write_text('def setup(ctx): pass')
        registry = PluginManager(self.root)
        context = registry.load('fixture')
        other = Mock()
        context.on('translation.after', Mock(side_effect=RuntimeError('private')))
        context.on('translation.after', other)
        registry.emit('translation.after', {})
        other.assert_called_once()

    def test_token_usage_contract(self):
        self.plugin()
        registry = PluginManager(self.root)
        for tokens in (-1, True, 1.2, 'many'):
            registry.load('fixture').provider = lambda r,s: TranslationResponse('text', tokens)
            with self.assertRaises(PluginError): registry.generate('fixture',TranslationRequest('','','','',''))

    def test_disable_drains_parallel_calls_before_cleanup_and_reenable(self):
        self.plugin()
        config = MemoryConfig()
        registry = PluginManager(self.root, lambda: config)
        barrier, release = threading.Barrier(3), threading.Event()
        results, errors = [], []
        def provider(*_):
            barrier.wait(3)
            if not release.wait(3): raise RuntimeError('Timeout')
            return TranslationResponse('ok')
        context = registry.load('fixture')
        context.provider = provider
        cleanup = context.shutdown = Mock()
        def generate():
            try: results.append(registry.generate('fixture',TranslationRequest('','','','','')).text)
            except Exception as exc: errors.append(exc)
        threads = [threading.Thread(target=generate) for _ in range(2)]
        for thread in threads: thread.start()
        try:
            barrier.wait(3)  # Both callbacks must run concurrently, not serially.
            config['PLUGINS'] = {'fixture':{'enabled':False}}
            self.assertTrue(registry.shutdown('fixture'))
            cleanup.assert_not_called()
            config['PLUGINS']['fixture']['enabled'] = True
            with self.assertRaises(PluginError): registry.load('fixture')
        finally:
            release.set()
            for thread in threads: thread.join(4)
        self.assertFalse(errors)
        self.assertEqual(results,['ok','ok'])
        cleanup.assert_called_once()
        self.assertIs(registry.load('fixture'),context)

    def test_global_shutdown_prevents_new_calls(self):
        self.plugin()
        registry = PluginManager(self.root)
        registry.shutdown()
        with self.assertRaises(PluginError): registry.generate('fixture',TranslationRequest('','','','',''))


class WebContractTests(unittest.TestCase):
    setUp = fixtures.WebTests.setUp
    login = fixtures.WebTests.login

    def test_api_errors_are_json_and_body_is_strict(self):
        self.login()
        url = '/api/v1/settings/plugins/deepseek'
        for body in ([], None, ''):
            response = self.client.post(url, data=json.dumps(body), content_type='application/json')
            self.assertEqual(response.status_code,400)
            self.assertFalse(response.json['success'])
        response = self.client.post(url,data='{}',content_type='text/plain')
        self.assertEqual(response.status_code,415)
        self.assertEqual(self.client.post(url,json={'payload': {}},headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)
        self.assertEqual(self.client.post(url,json={'payload': {}},headers={'Origin':'https://untrusted.example'}).status_code,403)
        response = self.client.post('/api/v1/plugins/missing/actions/run',json={'payload': {}})
        self.assertEqual(response.status_code,404)
        self.assertEqual(response.json['success'],False)
        self.assertEqual(self.client.post(url,data='{"settings": {"temperature": NaN}}',content_type='application/json').status_code,400)

    def test_failed_persistence_does_not_cleanup_or_disable_plugin(self):
        self.login()
        cleanup = self.registry.load('cloudflare_quick_tunnel').shutdown = Mock()
        with patch.object(self.config, 'update', return_value=False):
            response = post_settings(self.client, '/api/v1/settings/plugins/cloudflare_quick_tunnel',json={'enabled':False})
        self.assertEqual(response.status_code,503)
        self.assertTrue(self.registry.enabled('cloudflare_quick_tunnel'))
        cleanup.assert_not_called()

    def test_bad_settings_migration_does_not_block_other_plugin_settings(self):
        self.login()
        original = copy.deepcopy(self.config['PLUGINS']['deepseek'])
        failed_migration = Mock(side_effect=ValueError('PRIVATE migration value'))
        register = PluginContext.migrate_settings

        def register_migration(context, callback):
            register(context, failed_migration if context.plugin_id == 'deepseek' else callback)

        # Inject the failing callback before the real first load. Loading a
        # versioned provider first would already settle its saved migration.
        with patch.object(PluginContext, 'migrate_settings', register_migration):
            with self.assertLogs('plugin_manager') as logs:
                response = self.client.get('/api/v1/settings/plugins')
        failed_migration.assert_called_once_with(0, original['settings'])
        self.assertEqual(self.config['PLUGINS']['deepseek'], original)
        self.assertIsNone(self.registry.records['deepseek']['context'])
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('PRIVATE', response.get_data(as_text=True) + str(logs.output))
        rows = {row['id']: row for row in response.json['plugins']}
        self.assertTrue(rows['deepseek']['error'])
        self.assertFalse(rows['openai']['error'])
        self.assertEqual(post_settings(self.client, '/api/v1/settings/plugins/deepseek', json={'enabled': False}).status_code, 200)

    def test_concurrent_plugin_settings_commits_preserve_both_changes(self):
        barrier = threading.Barrier(2)
        results = []
        for pid in ('openai', 'deepseek'):
            self.registry.load(pid).settings_validator = lambda *_: barrier.wait(3)
        def save(pid):
            with self.app.test_client() as client:
                with client.session_transaction() as session: session.update(user_id=1,user_role='admin')
                results.append(post_settings(client, '/api/v1/settings/plugins/' + pid,json={'settings':{'model':'new-'+pid}}).status_code)
        threads = [threading.Thread(target=save,args=(pid,)) for pid in ('openai','deepseek')]
        for thread in threads: thread.start()
        for thread in threads: thread.join(5)
        self.assertEqual(results,[200,200])
        for pid in ('openai','deepseek'):
            self.assertEqual(self.registry.settings(pid)['model'],'new-'+pid)

    def test_unexpected_validator_error_is_redacted_and_not_saved(self):
        self.login()
        self.registry.load('deepseek').settings_validator = Mock(side_effect=ValueError('PRIVATE'))
        snapshot = self.client.get('/api/v1/settings/plugins')
        self.assertEqual(snapshot.status_code, 200)
        row = next(p for p in snapshot.json['plugins'] if p['id'] == 'deepseek')
        old = self.config.get_all()
        response = self.client.post('/api/v1/settings/plugins/deepseek', json={
            'revision': row['revision'], 'operation_id': uuid4().hex,
            'values': {'settings': {'model': 'changed'}}})
        self.assertEqual(response.status_code,400)
        self.assertNotIn('PRIVATE',response.get_data(as_text=True))
        self.assertEqual(old,self.config)

    def test_cleanup_failure_keeps_plugin_disabled_and_reports_warning(self):
        self.login()
        self.registry.load('cloudflare_quick_tunnel').shutdown = Mock(side_effect=RuntimeError('PRIVATE'))
        response = post_settings(self.client, '/api/v1/settings/plugins/cloudflare_quick_tunnel',json={'enabled':False})
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.json['warnings'])
        self.assertFalse(self.registry.enabled('cloudflare_quick_tunnel'))

    def test_slow_service_does_not_block_other_plugin_and_disable_drains_action(self):
        self.login()
        entered, release, finished, disabled = [threading.Event() for _ in range(4)]
        responses = []
        def slow(*args):
            entered.set()
            if not release.wait(5): raise RuntimeError('Test timed out')
            return {}
        context = self.registry.load('cloudflare_quick_tunnel')
        context.actions['status'] = slow
        cleanup = context.shutdown = Mock()
        def call_action():
            with self.app.test_client() as client:
                with client.session_transaction() as session: session.update(user_id=1,user_role='admin')
                responses.append(client.post('/api/v1/plugins/cloudflare_quick_tunnel/actions/status',json={'payload': {}}).status_code)
        def load_other(): self.registry.load('deepseek'); finished.set()
        def disable():
            with self.app.test_client() as client:
                with client.session_transaction() as session: session.update(user_id=1,user_role='admin')
                responses.append(post_settings(client, '/api/v1/settings/plugins/cloudflare_quick_tunnel',json={'enabled':False}).status_code)
                disabled.set()
        threads = [threading.Thread(target=f) for f in (call_action,load_other,disable)]
        threads[0].start()
        try:
            self.assertTrue(entered.wait(2))
            threads[1].start(); threads[2].start()
            self.assertTrue(finished.wait(2),'Unrelated plugin blocked by service action')
            self.assertTrue(disabled.wait(2), 'Disable should admit cancellation without waiting for the action')
            cleanup.assert_not_called()
        finally:
            release.set()
            for thread in threads:
                if thread.ident: thread.join(5)
        self.assertTrue(disabled.is_set())
        cleanup.assert_called_once()
        self.assertEqual(responses,[200,200])

    def test_actions_reject_non_object_payload_and_non_json_result(self):
        self.login()
        context = self.registry.load('cloudflare_quick_tunnel')
        url = '/api/v1/plugins/cloudflare_quick_tunnel/actions/status'
        self.assertEqual(self.client.post(url,json={'payload':[]}).status_code,400)
        context.actions['status'] = lambda *_: {'number':float('nan')}
        self.assertEqual(self.client.post(url,json={'payload': {}}).status_code,500)


if __name__ == '__main__': unittest.main(verbosity=2)
