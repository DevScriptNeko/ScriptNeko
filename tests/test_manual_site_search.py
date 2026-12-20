"""Offline search ranking and SDK names, with small synthetic manual pages."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_manual_site as manual

try:
    import mistune
    HAS_RENDERER = mistune.__version__ == manual.MISTUNE_VERSION
except ImportError:
    HAS_RENDERER = False


class SearchTests(unittest.TestCase):
    def setUp(self):
        # Exercise the renderer and indexer without collecting a full source bundle.
        self.site = manual.ManualSite.__new__(manual.ManualSite)
        self.site.downloads = {}

    def record(self, url, title, sections):
        headings = [(2, key, heading) for key, heading, _ in sections]
        body = '<h1>' + title + '</h1>' + ''.join(
            f'<h2 id="{key}">{heading}</h2><p>{text}</p>' for key, heading, text in sections)
        return self.site.search_record(dict(output=url, title=title, section='Guide'), body, headings)

    def check_results(self, pages, expected):
        if not shutil.which('node'):
            self.skipTest('Node is needed for the offline JavaScript search tests')
        js = (ROOT / 'tools/manual-site/assets/site.js').read_text('utf8')
        pure = js[js.index('const fold='):js.index('function openSearch')]
        pure += js[js.index('const guideIntents='):js.index('function highlight(')]
        runner = pure + """
const {pages, queries}=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const guides=prepareSearch(pages);
console.log(JSON.stringify(queries.map(query=>rankGuides(guides,query).map(hit=>
 hit.page.url+(hit.anchor?'#'+hit.anchor:'')))));
"""
        data = json.dumps(dict(pages=pages, queries=list(expected))).encode()
        result = subprocess.run(['node', '-e', runner], input=data, capture_output=True, check=True, timeout=15)
        for query, hits in zip(expected, json.loads(result.stdout), strict=True):
            with self.subTest(query=query):
                wanted = expected[query]
                if isinstance(wanted, list):
                    self.assertEqual(hits, wanted)
                else:
                    self.assertEqual(hits[:1], [wanted])

    def test_questions_exact_headings_phrases_and_word_boundaries(self):
        records = [
            self.record('plugins.html', 'Plugins and profiles', [('how', 'Download profiles', 'API key')]),
            self.record('unrelated.html', 'Examples', [('one', 'Download', 'First step'), ('two', 'Other', 'files')]),
            self.record('words.html', 'Other options', [('part', 'About files', 'Download your files')]),
            self.record('phrase.html', 'Quickstart', [('first', 'Start', 'Download files here')]),
            self.record('features/export-and-patch.html', 'Export and patching',
                        [('download-files', 'Download files', 'Save the translation')]),
            self.record('administration/settings.html', 'Settings',
                        [('translation-and-providers', 'Translation and providers', 'Configure your model')]),
            self.record('getting-started/first-translation.html', 'Translate a Steam game', []),
            self.record('getting-started/shared-project.html', 'Open a shared project', []),
            self.record('features/import-json.html', 'Practice with a JSON file', []),
            self.record('getting-started/game-compatibility.html', 'Game compatibility',
                        [('my-game-is-not-listed', 'My game is not listed', 'Check the edition')]),
        ]
        self.check_results(records, {
            'download files': ['features/export-and-patch.html#download-files', 'phrase.html#first', 'words.html#part'],
            'API key': 'administration/settings.html#translation-and-providers',
            'translate a game': 'getting-started/first-translation.html',
            'How do I translate a game?': 'getting-started/first-translation.html',
            'steam library': 'getting-started/first-translation.html',
            'sign in': 'getting-started/shared-project.html',
            'json example': 'features/import-json.html',
            'my game is not listed': 'getting-started/game-compatibility.html#my-game-is-not-listed',
            "my game isn't listed": 'getting-started/game-compatibility.html#my-game-is-not-listed',
            '409': [],
            'updateEntry': [],
        })

    def test_only_linked_contracts_are_indexed_and_codes_are_exact(self):
        path = 'downloads/source/schemas/entry-edits.openapi.json'
        self.site.downloads[path] = json.dumps({'paths': {
            '/api/v1/entries/{entry_id}': {'patch': {'operationId': 'updateEntry', 'responses': {'409': {}, '200': {}}}},
            '/api/v1/entries': {'get': {'operationId': 'listEntries', 'responses': {'503': {}, 'default': {}}}},
        }}).encode()
        self.site.downloads['downloads/source/schemas/unused.openapi.json'] = b'not indexed'
        api = self.record('reference/api.html', 'API', [
            ('editing', 'Editing', f'<a href="../{path}">Schema</a>'),
            ('edit-one-dialogue', 'Edit one dialogue', 'Save an entry'),
            ('resolve-a-409-conflict', 'Resolve a 409 conflict', 'Check the revision'),
            ('handle-a-423-lock', 'Handle a 423 lock', 'Keep the draft'),
        ])
        self.check_results([self.record('limits.html', 'Limits', [('max', 'Max', '4096 files')]), api], {
            'updateEntry': 'reference/api.html#edit-one-dialogue',
            'listEntries': 'reference/api.html#editing',
            'PATCH /api/v1/entries/{entry_id}': 'reference/api.html#edit-one-dialogue',
            '/api/v1/entries': 'reference/api.html#editing',
            '409': ['reference/api.html#resolve-a-409-conflict'],
            'HTTP 409': ['reference/api.html#resolve-a-409-conflict'],
            '4096': ['limits.html#max'],
            'HTTP 423': ['reference/api.html#handle-a-423-lock'],
            '503': ['reference/api.html#editing'],
            'updateEntry 503': [],
        })

    def test_game_rows_use_ordered_utf16_offsets_before_later_guidance(self):
        page = dict(output='getting-started/game-compatibility.html', title='Games', section='Guides')
        body = ('<h1>Games \U0001f3ae</h1><table><tr id="steam-123"><th scope="row">'
                '<strong>Moon &amp; Sky</strong> App ID 123 edition</th></tr></table>'
                '<h2 id="my-game-is-not-listed">My game is not listed</h2>Check the version')
        record = self.site.search_record(page, body, [(2, 'my-game-is-not-listed', 'My game is not listed')])
        self.assertEqual([h['id'] for h in record['headings']], ['steam-123', 'my-game-is-not-listed'])
        self.check_results([record], {
            '123': ['getting-started/game-compatibility.html#steam-123'],
            'Moon & Sky': ['getting-started/game-compatibility.html#steam-123'],
            'Check the version': ['getting-started/game-compatibility.html#my-game-is-not-listed'],
        })

    @unittest.skipUnless(HAS_RENDERER, 'Requires the pinned documentation renderer')
    def test_sdk_constructor_keeps_underscores_and_existing_fragment(self):
        page = dict(output='development/sdk-reference.html', title='SDK', section='Developer')
        body, headings = self.site.render(page, '# SDK\n\n#### PluginContext.__init__\n\nConstructor')
        self.assertIn('<h4 id="plugincontext-init"><code>PluginContext.__init__</code>', body)
        self.assertEqual(headings[-1][2], 'PluginContext.__init__')
        self.check_results([self.site.search_record(page, body, headings)], {
            'PluginContext.__init__': ['development/sdk-reference.html#plugincontext-init'],
            '__init__': ['development/sdk-reference.html#plugincontext-init'],
        })


if __name__ == '__main__':
    unittest.main()
