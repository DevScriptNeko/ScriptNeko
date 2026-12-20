"""Per-call Jinja reuse preserves include ordering and validation boundaries."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from jinja2 import Environment, TemplateSyntaxError
from scriptneko.themes import dom


class ThemeValidationReuseTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.package = self.root / 'custom'
        self.package.mkdir()
        (self.root / 'schemas').mkdir()
        self.contract = {'assets': ['theme.css'], 'pages': {
            'first.html': {'elements': {'first': {'tag': 'main'}}, 'slots': ['common'],
                           'host_includes': ['@host/two.html', '@host/two.html', '@host/one.html'],
                           'scripts': ['sample.js', 'sample.js']},
            'second.html': {'elements': {'second': {'tag': 'main'}}, 'slots': ['common'],
                            'host_includes': ['@host/two.html'], 'scripts': ['sample.js']},
        }}
        (self.root / 'schemas/theme-dom-v2.json').write_text(json.dumps(self.contract), encoding='utf-8')
        self.manifest = {'dom_contract': 2, 'api_version': 4, 'assets': ['theme.css'],
                         'templates': ['first.html', 'second.html', 'shared.html', 'leaf.html']}
        self.write('first.html', '<main id="first"></main>{% include "shared.html" %}{% include "shared.html" %}{% include "@host/one.html" %}')
        self.write('second.html', '<main id="second"></main>{% include "shared.html" %}')
        self.write('shared.html', '<section data-ui-slot="common">{% include "leaf.html" %}</section>')
        self.write('leaf.html', '<script src="{{ url_for(\'static\', filename=\'sample.js\') }}"></script>{% include "@host/two.html" %}')
        self.root_patch = patch.object(dom, 'ROOT', self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def write(self, name, text):
        path = self.package / name
        path.write_text(text, encoding='utf-8')
        return path

    def test_distinct_sources_parse_once_while_duplicate_includes_keep_order(self):
        environment = Environment()
        with patch.object(dom, 'Environment', return_value=environment), patch.object(environment, 'parse', wraps=environment.parse) as parse:
            dom.validate_package(self.package, self.manifest)
        self.assertEqual(parse.call_count, 4)
        expanded, hosts = dom.expanded_source(self.package, 'first.html')
        self.assertEqual(hosts, ['@host/two.html', '@host/two.html', '@host/one.html'])
        self.assertEqual(expanded.count("filename='sample.js'"), 2)

    def test_next_validation_observes_an_edited_source_and_new_include(self):
        dom.validate_package(self.package, self.manifest)
        self.write('leaf.html', '{% if %}')
        with self.assertRaises(TemplateSyntaxError):
            dom.validate_package(self.package, self.manifest)
        self.write('leaf.html', '{% include "undeclared.html" %}')
        self.write('undeclared.html', 'Undeclared source')
        with self.assertRaisesRegex(ValueError, 'undeclared template include: undeclared.html'):
            dom.validate_package(self.package, self.manifest)

    def test_cached_source_does_not_bypass_containment_or_missing_file_checks(self):
        outside = self.root / 'outside.html'
        outside.write_text('outside', encoding='utf-8')
        sources = dom._SourceCache()
        sources.read(outside)
        with self.assertRaisesRegex(ValueError, 'outside package'):
            dom.expanded_source(self.package, '../outside.html', _sources=sources)
        leaf = self.package / 'leaf.html'
        sources.read(leaf)
        leaf.unlink()
        with self.assertRaisesRegex(ValueError, 'Missing template'):
            dom.expanded_source(self.package, 'leaf.html', _sources=sources)

    def test_parse_reuse_preserves_lexical_open_failures_and_observes_changed_bytes(self):
        sources = dom._SourceCache()
        leaf = self.package / 'leaf.html'
        sources.read(leaf)
        alias = self.package / 'missing/../leaf.html'
        original_read = Path.read_text
        def read(path, *args, **kwargs):
            if path == alias:
                raise OSError('Synthetic lexical path open failure')
            return original_read(path, *args, **kwargs)
        with patch.object(Path, 'read_text', autospec=True, side_effect=read):
            with self.assertRaisesRegex(OSError, 'lexical path open failure'):
                sources.read(alias)
        leaf.write_text('{% if %}', encoding='utf-8')
        with self.assertRaises(TemplateSyntaxError):
            sources.read(leaf)

    def test_cycles_and_deep_revisits_of_an_already_parsed_leaf_remain_invalid(self):
        self.write('cycle.html', '{% include "cycle.html" %}')
        with self.assertRaisesRegex(ValueError, 'Cyclic or overly deep'):
            dom.expanded_source(self.package, 'cycle.html')
        self.write('first.html', '{% include "leaf.html" %}{% include "level0.html" %}')
        for index in range(31):
            self.write('level' + str(index) + '.html', '{% include "' + ('leaf.html' if index == 30 else 'level' + str(index + 1) + '.html') + '" %}')
        with self.assertRaisesRegex(ValueError, 'Cyclic or overly deep'):
            dom.expanded_source(self.package, 'first.html')

    def test_same_filename_in_two_packages_has_separate_parse_identity(self):
        bundled = self.root / 'appearance/neko'
        bundled.mkdir(parents=True)
        (bundled / 'shared.html').write_text('<aside>Bundled source</aside>', encoding='utf-8')
        self.write('first.html', '{% include "shared.html" %}{% include "neko/shared.html" %}')
        expanded, _ = dom.expanded_source(self.package, 'first.html')
        self.assertIn('data-ui-slot="common"', expanded)
        self.assertIn('Bundled source', expanded)
        self.assertLess(expanded.index('data-ui-slot="common"'), expanded.index('Bundled source'))


if __name__ == '__main__':
    unittest.main()
