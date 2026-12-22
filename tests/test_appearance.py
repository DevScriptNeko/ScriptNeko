"""Appearance discovery, persistence and access checks with temporary files."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from flask import Flask, render_template, url_for
import appearance
from appearance_admin_helpers import administration, select_template
from test_plugins import MemoryConfig

PAGES = ['index.html', 'translator.html', 'editor.html', 'editor_stats.html',
         'editor_access.html', 'login.html', 'my_projects.html']


def create_package(root, identity):
    package = root / identity
    package.mkdir()
    for name in PAGES:
        (package / name).write_text("{% include 'neko/" + name + "' %}", encoding='utf-8')
    (package / 'theme.css').write_text(':root { --primary: #123456; }', encoding='utf-8')
    manifest = dict(id=identity, name=identity, api_version=4, css=['theme.css'],
                    templates=PAGES, assets=['theme.css'])
    (package / 'template.json').write_text(json.dumps(manifest), encoding='utf-8')
    return package, manifest


class AppearanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        create_package(root, 'fixture')
        bad, manifest = create_package(root, 'bad')
        (bad / 'template.json').write_text(json.dumps(manifest | {'css': ['../fixture/theme.css']}))
        self.registry = appearance.AppearanceRegistry(root)
        self.config = MemoryConfig()
        self.app = self.make_app(self.registry, self.config)
        self.client = self.app.test_client()

    @staticmethod
    def make_app(registry, config):
        app = Flask(__name__, static_folder=None, template_folder=None)
        app.secret_key = 'fixture'
        appearance.install(app, registry=registry, config=config, administration=administration(registry, config))
        return app

    def login(self, role='admin'):
        with self.client.session_transaction() as session:
            session['user_id'] = 1; session['user_role'] = role

    def test_discovery_rejects_escape_and_retains_neko_fallback(self):
        self.assertEqual(set(self.registry.templates), {'neko', 'fixture'})
        self.assertEqual(len(self.registry.errors), 1)
        self.assertEqual(self.registry.selected({'UI_TEMPLATE': 'deleted'})['name'], 'Neko V3')

    def test_admin_selection_persists_and_rejects_unknown(self):
        self.login()
        self.assertEqual(select_template(self.client, 'fixture').status_code, 200)
        self.assertEqual(self.config['UI_TEMPLATE'], 'fixture')
        self.assertEqual(self.client.get('/api/v1/settings/appearance').json['selected'], 'fixture')
        for value in ('missing', [], None):
            self.assertEqual(select_template(self.client, value).status_code, 400)
        self.assertEqual(self.config['UI_TEMPLATE'], 'fixture')

    def test_write_permissions_and_origin(self):
        self.assertEqual(select_template(self.client, 'fixture').status_code, 401)
        self.login('translator')
        self.assertEqual(select_template(self.client, 'fixture').status_code, 403)
        self.login()
        self.assertEqual(select_template(self.client, 'fixture', headers={'Origin': 'https://untrusted.example'}).status_code, 403)

    def test_only_manifest_css_is_public(self):
        with self.client.get('/appearance/assets/fixture/theme.css') as response:
            self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.get('/appearance/assets/fixture/template.json').status_code, 404)
        self.assertEqual(self.client.get('/appearance/assets/fixture/../theme.css').status_code, 404)

    def test_complete_packages_switch_html_includes_and_assets_without_stale_cache(self):
        root = Path(self.tmp.name)
        pages = PAGES
        for tid in ('first', 'second'):
            package = root / tid
            html_dir = asset_dir = package
            html_dir.mkdir(parents=True)
            asset_dir.mkdir(exist_ok=True)
            for name in pages:
                (html_dir / name).write_text(tid + " {% include 'part.html' %} {{ appearance_url('theme.css') }} {{ url_for('static', filename='script.js') }}")
            (html_dir / 'part.html').write_text(tid + '-part')
            (asset_dir / 'theme.css').write_text('/* ' + tid + ' */')
            (package / 'template.json').write_text(json.dumps({'id': tid, 'name': tid, 'api_version': 4, 'templates': pages + ['part.html'], 'assets': ['theme.css']}))
        registry = appearance.AppearanceRegistry(root)
        app = Flask('packages', static_folder=None, template_folder=None)
        appearance.install(app, registry=registry, config=self.config, administration=administration(registry, self.config))
        app.add_url_rule('/', view_func=lambda: render_template('index.html'))
        client = app.test_client()
        for tid in ('first', 'second', 'first'):
            self.config['UI_TEMPLATE'] = tid
            html = client.get('/').get_data(as_text=True)
            self.assertIn(tid + ' ' + tid + '-part', html)
            asset_url = '/appearance/assets/' + tid + '/theme.css'
            self.assertIn(asset_url, html)
            self.assertIn('/static/script.js', html)
            self.assertNotIn('?ui=', html)
            with client.get(asset_url) as response:
                self.assertIn(tid, response.get_data(as_text=True))
        self.assertEqual(client.get('/appearance/assets/first/static/../template.json').status_code, 404)
        self.assertEqual(client.get('/appearance/assets/first/static/theme.css').status_code, 404)
        for name in ('template.json', 'index.html', 'part.html', '../first/template.json'):
            self.assertEqual(client.get('/appearance/assets/second/' + name).status_code, 404)

    def test_unsupported_versions_preserve_files_and_config_with_explicit_diagnostics(self):
        root = Path(self.tmp.name)
        package = root / 'fixture'
        manifest = json.loads((package / 'template.json').read_text())
        self.login()
        self.config['UI_TEMPLATE'] = 'fixture'
        for version in (1, 2, 3, True, '4', 4.0, None, 5):
            with self.subTest(version=version):
                (package / 'template.json').write_text(json.dumps(manifest | {'api_version': version}))
                before = {p.name: p.read_bytes() for p in package.iterdir()}
                registry = appearance.AppearanceRegistry(root)
                self.client = self.make_app(registry, self.config).test_client()
                self.login()
                result = self.client.get('/api/v1/settings/appearance').json
                self.assertEqual((result['selected'], result['configured']), ('neko', 'fixture'))
                error = next(row for row in result['errors'] if row['directory'] == 'fixture')
                self.assertIn('migrate', error['error'])
                self.assertIn('api_version: 4', error['error'])
                self.assertEqual(select_template(self.client, 'fixture').status_code, 400)
                self.assertEqual(self.client.get('/appearance/assets/fixture/theme.css').status_code, 404)
                self.assertEqual(self.config['UI_TEMPLATE'], 'fixture')
                self.assertEqual(before, {p.name: p.read_bytes() for p in package.iterdir()})
        (package / 'template.json').write_text(json.dumps(manifest))
        self.client = self.make_app(appearance.AppearanceRegistry(root), self.config).test_client()
        self.login()
        self.assertEqual(self.client.get('/api/v1/settings/appearance').json['selected'], 'fixture')

    def test_request_selection_is_consistent_but_not_cached_across_requests(self):
        presentation = self.app.extensions['scriptneko.appearance']
        self.config['UI_TEMPLATE'] = 'fixture'
        with self.app.app_context():
            with self.app.test_request_context('/'):
                before = presentation.current_template()
                self.config['UI_TEMPLATE'] = 'neko'
                self.assertIs(presentation.current_template(), before)
                self.assertIn('/fixture/', presentation.appearance_url('theme.css'))
            with self.app.test_request_context('/'):
                self.assertEqual(presentation.current_template()['id'], 'neko')
                self.assertIn('/neko/', presentation.appearance_url('theme.css'))

    def test_identical_package_ids_have_independent_loaders_and_configuration(self):
        apps = []
        for marker in ('first-installation', 'second-installation'):
            root = Path(self.tmp.name) / marker
            root.mkdir()
            package, manifest = create_package(root, 'shared')
            for name in PAGES:
                (package / name).write_text(marker + " {% include 'part.html' %} {{ appearance_url('theme.css') }}")
            (package / 'part.html').write_text(marker + '-part')
            (package / 'theme.css').write_text('/* ' + marker + ' */')
            manifest['templates'].append('part.html')
            (package / 'template.json').write_text(json.dumps(manifest))
            app = self.make_app(appearance.AppearanceRegistry(root), MemoryConfig(UI_TEMPLATE='shared'))
            app.add_url_rule('/', view_func=lambda: render_template('index.html'))
            apps.append(app)
        first, second = apps
        # Deliberately load the first app's environment inside another app's context.
        with second.test_request_context('/'):
            template = first.jinja_env.get_template('index.html')
            self.assertIn('first-installation first-installation-part', template.render())
            self.assertIn('second-installation second-installation-part', render_template('index.html'))
        for app, marker in ((first, 'first-installation'), (second, 'second-installation'), (first, 'first-installation')):
            client = app.test_client()
            self.assertIn(marker + ' ' + marker + '-part', client.get('/').text)
            with client.get('/appearance/assets/shared/theme.css') as response:
                self.assertIn(marker, response.text)
        client = first.test_client()
        with client.session_transaction() as session:
            session.update(user_id=1, user_role='admin')
        self.assertEqual(select_template(client, 'neko').status_code, 200)
        self.assertEqual(second.extensions['scriptneko.appearance'].config['UI_TEMPLATE'], 'shared')

    def test_failed_selection_does_not_change_saved_package(self):
        self.login()
        self.config['UI_TEMPLATE'] = 'neko'
        with patch.object(self.config, 'update', return_value=False):
            response = select_template(self.client, 'fixture')
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.client.get('/api/v1/settings/appearance').json['selected'], 'neko')

    def test_api4_does_not_search_legacy_template_or_asset_directories(self):
        root = Path(self.tmp.name)
        package = root / 'fixture'
        for name, directory in [('index.html', 'templates'), ('theme.css', 'static')]:
            with self.subTest(name=name):
                target = package / directory
                target.mkdir()
                (package / name).rename(target / name)
                self.assertNotIn('fixture', appearance.AppearanceRegistry(root).templates)
                (target / name).rename(package / name)
                self.assertIn('fixture', appearance.AppearanceRegistry(root).templates)

    def test_neko_is_complete_flat_presentation_package(self):
        import re
        package = self.registry.paths['neko']
        manifest = self.registry.templates['neko']
        self.assertEqual(manifest['api_version'], 4)
        self.assertFalse(any(p.is_dir() for p in package.iterdir()))
        self.assertEqual(sorted(p.name for p in package.glob('*.css')),
                         ['editor-actions.css', 'native-overlay.css', 'overlay-editor.css',
                          'project-share.css', 'theme.css'])
        self.assertFalse(list(package.glob('*.js')))
        for name in manifest['templates']:
            source = (package / name).read_text(encoding='utf-8')
            self.assertNotRegex(source, r'<style\b')
            if '<html' in source:
                self.assertEqual(source.count("appearance_url('theme.css')"), 1)
                self.assertIn('data-neko-page="' + Path(name).stem + '"', source)
            for attributes, body in re.findall(r'<script\b([^>]*)>(.*?)</script>', source, re.S | re.I):
                if re.search(r'''\btype\s*=\s*(['"])application/json\1''', attributes, re.I):
                    if body.strip():
                        self.assertIn('|tojson', body.replace(' ', ''), name)
                else:
                    self.assertFalse(body.strip(), name)

    def test_package_decoration_resolves_declared_defaults_without_config_writes(self):
        presentation = self.app.extensions['scriptneko.appearance']
        before = self.config.get_all()
        with self.app.test_request_context('/'):
            context = presentation.template_context()
        for mode in ('light', 'dark'):
            self.assertEqual(context['appearance_default_images'][mode], {
                'sidebar': '/appearance/assets/neko/neko-sidebar-sakura.png',
                'topbar': '/appearance/assets/neko/neko-topbar-sakura.png'})
        self.assertEqual(self.config.get_all(), before)
        from io import BytesIO
        from PIL import Image
        for slot in ('sidebar', 'topbar'):
            with self.client.get(context['appearance_default_images']['light'][slot]) as response:
                self.assertEqual(response.mimetype, 'image/png')
                with Image.open(BytesIO(response.data)) as image:
                    self.assertEqual(image.format, 'PNG')
                    image.load()
                    self.assertGreater(image.width, 0)
                    self.assertGreater(image.height, 0)
        self.config['UI_TEMPLATE'] = 'fixture'
        with self.app.test_request_context('/'):
            self.assertEqual(presentation.template_context()['appearance_default_images'], {
                mode: {'sidebar': None, 'topbar': None} for mode in ('light', 'dark')})

    def test_sakura_transport_preserves_pixels_alpha_profiles_and_originals(self):
        from io import BytesIO
        from PIL import Image, features

        for name in ("neko-sidebar-sakura.png", "neko-topbar-sakura.png"):
            path = self.registry.asset("neko", name)
            original = path.read_bytes()
            url = "/appearance/assets/neko/" + name
            for accept in ("*/*", "image/png", "image/webp;q=0,image/*", "image/webp;q=0.2,image/png"):
                with self.client.get(url, headers={"Accept": accept}) as response:
                    self.assertIn("Accept", response.vary)
                    self.assertEqual(response.mimetype, "image/png")
                    self.assertEqual(response.data, original)
                    png_tag = response.headers["ETag"]
            headers = {"Accept": "image/webp,image/*,*/*;q=0.8"}
            with self.client.get(url, headers=headers | {"If-None-Match": png_tag}) as response:
                if not features.check("webp"):
                    self.assertEqual(response.status_code, 304)
                    continue
                self.assertEqual(response.status_code, 200)
                self.assertIn("Accept", response.vary)
                self.assertEqual(response.mimetype, "image/webp")
                self.assertLess(len(response.data), len(original))
                webp_tag = response.headers["ETag"]
                self.assertNotEqual(png_tag, webp_tag)
                with Image.open(BytesIO(original)) as png, Image.open(BytesIO(response.data)) as webp:
                    self.assertEqual(webp.size, png.size)
                    self.assertEqual(webp.info.get("icc_profile"), png.info.get("icc_profile"))
                    self.assertTrue(webp.convert("RGBA").tobytes() == png.convert("RGBA").tobytes())
            with self.client.get(url, headers=headers | {"If-None-Match": webp_tag}) as response:
                self.assertEqual(response.status_code, 304)
                self.assertIn("Accept", response.vary)
            self.assertEqual(path.read_bytes(), original)

    def test_theme_stylesheet_gzip_negotiation_and_fallback(self):
        import gzip
        url = "/appearance/assets/neko/theme.css"
        original = self.registry.asset("neko", "theme.css").read_bytes()
        headers = {"Accept-Encoding": "gzip, deflate, br"}
        with self.client.get(url, headers=headers) as response:
            self.assertEqual(response.mimetype, "text/css")
            self.assertEqual(response.content_encoding, "gzip")
            self.assertIn("Accept-Encoding", response.vary)
            self.assertLess(len(response.data), len(original))
            self.assertEqual(gzip.decompress(response.data), original)
            tag = response.headers["ETag"]
        with self.client.get(url, headers=headers | {"If-None-Match": tag}) as response:
            self.assertEqual(response.status_code, 304)
            self.assertIn("Accept-Encoding", response.vary)
        with self.client.get(url, headers={"Accept-Encoding": "gzip;q=0", "If-None-Match": tag}) as response:
            self.assertIsNone(response.content_encoding)
            self.assertEqual(response.data, original)
            self.assertIn("Accept-Encoding", response.vary)
        with self.client.get("/appearance/assets/fixture/theme.css", headers=headers) as response:
            self.assertIsNone(response.content_encoding)
        with patch.object(appearance, "_bundled_variant", side_effect=OSError("unavailable")):
            with self.client.get(url, headers=headers) as response:
                self.assertEqual(response.data, original)
                self.assertIsNone(response.content_encoding)

    def test_package_decoration_rejects_unknown_slots_modes_and_undeclared_assets(self):
        package = Path(self.tmp.name) / 'fixture'
        manifest = json.loads((package / 'template.json').read_text())
        valid = {mode: {'sidebar': 'theme.css', 'topbar': None} for mode in ('light', 'dark')}
        for defaults in (None, [], {}, {'light': {'sidebar': None, 'topbar': None}},
                         {mode: {'sidebar': None, 'unknown': None} for mode in ('light', 'dark')},
                         valid, {mode: {'sidebar': 'unlisted.png', 'topbar': None} for mode in ('light', 'dark')},
                         {mode: {'sidebar': '../outside.png', 'topbar': None} for mode in ('light', 'dark')}):
            with self.subTest(defaults=defaults):
                (package / 'template.json').write_text(json.dumps(manifest | {'default_images': defaults}))
                registry = appearance.AppearanceRegistry(Path(self.tmp.name))
                self.assertNotIn('fixture', registry.templates)
                self.assertIn('Default image', next(row['error'] for row in registry.errors if row['directory'] == 'fixture'))


if __name__ == '__main__':
    unittest.main(verbosity=2)
