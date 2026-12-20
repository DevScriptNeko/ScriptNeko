"""Targeted safety contracts for locale use analysis; no app data or server."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from locale_usage import analyse, html_usage, python_usage, runtime_files
from check_locales import has_errors


class LocaleUsageTests(unittest.TestCase):
    def test_maps_native_and_jinja_branches_are_usage(self):
        keys = {'native.saving', 'native.failed', 'v3.shell.editor', 'v3.shell.translator'}
        result = python_usage("captions = {'saving': 'native.saving'}\nself.tr('native.failed')\nself.tr(captions[state])", 'src/native.py', keys)
        self.assertEqual({item['key'] for item in result['references']}, {'native.saving', 'native.failed'})
        html = html_usage('data-i18n="{% if project %}v3.shell.editor{% else %}v3.shell.translator{% endif %}"', 'templates/sidebar.html', keys)
        self.assertEqual({item['key'] for item in html['references']}, {'v3.shell.editor', 'v3.shell.translator'})

    def test_combined_usage_keeps_dynamic_and_reports_only_confirmed_unused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            js = root / 'feature.js'
            js.write_text("const ui=k=>I18N.t('caption.'+k);ui('active');t('roles.'+user.role);t('missing.caption');host.t('panel.title');", encoding='utf-8')
            native = root / 'native.py'
            native.write_text("states={'saving':'native.saving'}\nself.tr(states[key])", encoding='utf-8')
            english = dict.fromkeys(['caption.active', 'caption.dead', 'roles.editor', 'native.saving', 'plugins.demo.panel.title'], 'English')
            result = analyse(root, english, files=[js, native], host_keys=set(english) - {'plugins.demo.panel.title'})
            self.assertEqual(result['confirmed_unused'], ['caption.dead'])
            self.assertIn('roles.editor', result['retained_dynamic'])
            self.assertIn('native.saving', result['retained_direct'])
            self.assertEqual([item['key'] for item in result['missing_references']], ['missing.caption'])

    def test_check_fails_unused_missing_or_parse_error_without_deleting(self):
        base = {'diagnostics': [], 'missing_references': [], 'parse_errors': [], 'confirmed_unused': []}
        self.assertFalse(has_errors(base))
        for field in base:
            bad = dict(base, **{field: ['problem']})
            self.assertTrue(has_errors(bad), field)
            self.assertEqual(has_errors(bad, allow_unused=True), field != 'confirmed_unused')

    def test_dynamic_jinja_attribute_retains_only_its_anchored_family(self):
        source = '<span data-i18n="moduleAccess.module.{{ code }}">Label</span>'
        result = html_usage(source, 'panel.html', set())
        self.assertEqual(result['references'], [])
        self.assertEqual([row['pattern'] for row in result['families']], ['moduleAccess.module.*'])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            page = root / 'panel.html'
            page.write_text(source, encoding='utf-8')
            keys = {'moduleAccess.module.tasks', 'moduleAccess.module.chat', 'unrelated.old'}
            report = analyse(root, dict.fromkeys(keys, 'Caption'), files=[page])
            self.assertEqual(report['confirmed_unused'], ['unrelated.old'])

    def test_runtime_inventory_excludes_docs_tests_and_catalogs_but_covers_examples(self):
        files = [file.relative_to(ROOT).as_posix() for file in runtime_files(ROOT)]
        self.assertFalse(any(file.startswith(('docs/', 'tests/', 'tools/', 'locales/')) for file in files))
        self.assertIn('examples/plugins/workbench/panel.js', files)
        self.assertIn('examples/themes/plum/editor.html', files)
        self.assertIn('src/scriptneko/desktop/renderer.py', files)

    def test_complete_korean_preserves_source_keys_and_has_real_translations(self):
        english = json.loads((ROOT / 'locales/en.json').read_text(encoding='utf-8'))['messages']
        korean = json.loads((ROOT / 'locales/ko.json').read_text(encoding='utf-8'))['messages']
        self.assertEqual(set(english), set(korean))
        self.assertNotEqual(korean['v3.projects.heading'], english['v3.projects.heading'])
        self.assertTrue(any(any('\uac00' <= char <= '\ud7a3' for char in value) for value in korean.values()))


if __name__ == '__main__':
    unittest.main()
