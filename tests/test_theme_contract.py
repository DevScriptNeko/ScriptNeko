"""An independently installed presentation package uses the same working host."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from appearance import AppearanceRegistry
from scriptneko.themes.dom import validate_package

ROOT = Path(__file__).resolve().parents[1]


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        shutil.copytree(ROOT / 'appearance/neko', self.root / 'custom')
        path = self.root / 'custom/template.json'
        self.manifest = json.loads(path.read_text(encoding='utf-8')) | {'id': 'custom', 'name': 'Custom'}
        path.write_text(json.dumps(self.manifest), encoding='utf-8')

    def test_missing_text_input_or_shared_bootstrap_rejects_package_with_fallback(self):
        page = self.root / 'custom/editor.html'
        panel = self.root / 'custom/editor-workspace.html'
        original_page = page.read_text(encoding='utf-8')
        original_panel = panel.read_text(encoding='utf-8')
        cases = [(panel, original_panel.replace('id="tgt-ta"', 'id="wrong"')),
                 (page, original_page.replace("{% include '@host/appearance_assets.html' %}", '')),
                 (panel, original_panel.replace('<textarea class="dlg-ta" id="tgt-ta"', '<input class="dlg-ta" id="tgt-ta"')),
                 (page, '{% if %}')]
        for path, source in cases:
            page.write_text(original_page, encoding='utf-8')
            panel.write_text(original_panel, encoding='utf-8')
            path.write_text(source, encoding='utf-8')
            registry = AppearanceRegistry(self.root)
            self.assertNotIn('custom', registry.templates)
            self.assertTrue(registry.errors)
            self.assertEqual(registry.selected({'UI_TEMPLATE': 'custom'})['id'], 'neko')

    def test_classes_palette_and_layout_can_change_while_contract_survives(self):
        path = self.root / 'custom/editor.html'
        source = path.read_text(encoding='utf-8').replace('class="app-shell"', 'class="my-layout"')
        path.write_text(source, encoding='utf-8')
        (self.root / 'custom/theme.css').write_text(':root { --primary: purple; }')
        validate_package(self.root / 'custom', self.manifest)

    def test_editor_action_contract_rejects_legacy_globals_and_unknown_actions(self):
        path = self.root / 'custom/editor-workspace.html'
        source = path.read_text(encoding='utf-8')
        for invalid in ('nextDialogue()', 'ScriptNekoEditor.actions.missingAction()'):
            with self.subTest(handler=invalid):
                path.write_text(source.replace('ScriptNekoEditor.actions.nextDialogue()', invalid), encoding='utf-8')
                with self.assertRaises(ValueError):
                    validate_package(self.root / 'custom', self.manifest)

    def test_undeclared_include_is_rejected_before_rendering(self):
        manifest = dict(self.manifest)
        manifest['templates'] = [name for name in manifest['templates'] if name != 'editor-workspace.html']
        with self.assertRaisesRegex(ValueError, 'undeclared template include: editor-workspace.html'):
            validate_package(self.root / 'custom', manifest)

    def test_example_inherits_explicitly_and_copies_no_host_scripts(self):
        registry = AppearanceRegistry(ROOT / 'examples/themes')
        self.assertEqual(registry.errors, [])
        validate_package(registry.paths['plum'], registry.templates['plum'])
        self.assertEqual(list(registry.paths['plum'].rglob('*.js')), [])


import test_plugin_app as fixture


class ExampleAppTests(unittest.TestCase):
    def test_example_real_pages_use_selected_assets_and_host_csrf_controllers(self):
        with fixture.application_fixture(appearance_root=ROOT / 'examples/themes') as app:
            runtime = app.extensions['scriptneko']
            runtime.config.update({'UI_TEMPLATE': 'plum'})
            client = runtime.app.test_client()
            fixture.authenticate(client)
            for url in ('/', '/translator/Fixture/', '/editor/Fixture/'):
                response = client.get(url)
                self.assertEqual(response.status_code, 200, url)
                source = response.get_data(as_text=True)
                self.assertIn('/appearance/assets/plum/theme.css', source)
                self.assertIn('/static/api-client.js', source)
                self.assertIn('name="csrf-token"', source)
                self.assertIn('/static/favicon.svg?v=full-logo1', source)
                for legacy in ('header-head.svg', 'logo-transparent.svg', 'neko-loading-static.svg', 'neko-loading.svg'):
                    self.assertNotIn(legacy, source)
            for name in ('theme.css', 'overlay-editor.css', 'scriptneko-mascot.png'):
                with client.get('/appearance/assets/plum/' + name) as response:
                    self.assertEqual(response.status_code, 200, name)
            # Legacy themes can still request both SVGs explicitly.
            for name in ('neko-loading.svg', 'neko-loading-static.svg'):
                with client.get('/appearance/assets/neko/' + name) as response:
                    self.assertEqual(response.status_code, 200, name)
                    self.assertIn(b'<svg', response.data)
            for name in ('nekogif.gif', 'nekogif1.gif', 'nekogif2.gif', 'nekogif3.gif', 'nekogif4.gif'):
                with client.get('/appearance/assets/neko/' + name) as response:
                    self.assertEqual(response.status_code, 200, name)
                    self.assertEqual(response.mimetype, 'image/gif')
                    self.assertEqual(response.data, (ROOT / 'appearance/neko' / name).read_bytes())
