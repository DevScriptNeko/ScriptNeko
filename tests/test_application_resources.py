"""Relocated application resources cannot be replaced by the launch directory."""
from pathlib import Path
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

from scriptneko.resources import application_root


ROOT = Path(__file__).resolve().parents[1]


class ApplicationResourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix='ScriptNeko resources ')
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.root = Path(cls.temporary.name).resolve()
        cls.app = cls.root / 'Moved release żółw 日本語/system/app'
        cls.app.mkdir(parents=True)
        # Application-owned code and public presentation/schema files only.
        # No private data, downloaded plugins or game files enter this fixture.
        for name in ('src', 'appearance', 'schemas', 'locales', 'templates'):
            shutil.copytree(ROOT / name, cls.app / name,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        project = tomllib.loads((ROOT / 'pyproject.toml').read_text('utf-8'))
        for name in project['tool']['setuptools']['py-modules']:
            shutil.copyfile(ROOT / (name + '.py'), cls.app / (name + '.py'))
        # GamePatchReleases imports these bundled engines even without an
        # installed game. Relocate them with the package's category resolver.
        bundled = cls.app / 'plugins'
        bundled.mkdir()
        shutil.copyfile(ROOT / 'plugins/__init__.py', bundled / '__init__.py')
        for engine in ('vn_kirikiri', 'vn_luca', 'vn_narcissu_native', 'vn_ponscripter', 'vn_unity_container'):
            shutil.copytree(ROOT / 'plugins/engines' / engine, bundled / 'engines' / engine,
                            ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        (cls.app / 'static').mkdir()
        (cls.app / 'static/resource-probe.txt').write_text('bundled resource', encoding='utf-8')
        cls.decoy = cls.root / 'Unrelated launch directory'
        cls.decoy.mkdir()
        # Each directory exists, so an accidental cwd fallback would be visible.
        for name in ('appearance', 'schemas', 'locales', 'templates', 'plugins', 'static'):
            (cls.decoy / name).mkdir()

    def run_relocated(self, program):
        environment = dict(os.environ, SCRIPTNEKO_APP_ROOT=str(self.decoy),
                           SCRIPTNEKO_DATA_DIR=str(self.decoy / 'wrong data'))
        # -I ignores PYTHONIOENCODING. Keep the system locale for application
        # files but match both redirected streams to the parent decoder.
        program = ("import sys\n"
                   "sys.stdout.reconfigure(encoding='utf-8')\n"
                   "sys.stderr.reconfigure(encoding='utf-8', errors='backslashreplace')\n"
                   + program)
        result = subprocess.run(
            [sys.executable, '-I', '-B', '-c', program, str(self.app), str(self.root)],
            cwd=self.decoy, env=environment, capture_output=True, text=True,
            encoding='utf-8', timeout=90)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_resolver_is_relocatable_stdlib_only_and_does_not_create_directories(self):
        self.assertEqual(application_root(), ROOT)
        fixture = self.root / 'standalone 日本語/system/app/src/scriptneko/resources.py'
        fixture.parent.mkdir(parents=True)
        shutil.copyfile(ROOT / 'src/scriptneko/resources.py', fixture)
        before = sorted(path.relative_to(fixture.parents[2]).as_posix()
                        for path in fixture.parents[2].rglob('*'))
        module = runpy.run_path(str(fixture))
        self.assertEqual(module['application_root'](), fixture.parents[2])
        self.assertEqual(before, sorted(path.relative_to(fixture.parents[2]).as_posix()
                                       for path in fixture.parents[2].rglob('*')))

    def test_default_and_explicit_registries_use_relocated_resources(self):
        self.run_relocated(r'''
import sys
from pathlib import Path
app, temporary = map(Path, sys.argv[1:])
sys.path[:0] = [str(app / 'src'), str(app)]
import scriptneko.resources as resources
assert resources.application_root() == app
assert Path(resources.__file__).is_relative_to(app)
from appearance import AppearanceRegistry, PackageLoader, static_asset
from plugin_manager import PluginManager
from plugin_manifest import SCHEMA_PATH
from native_overlay_theme import NativeThemeRegistry
from scriptneko.localization import Localizations
from scriptneko.themes.dom import ROOT as theme_root
from scriptneko.game_assets.catalog import _SCHEMA
assert SCHEMA_PATH == app / 'schemas/plugin-v2.schema.json'
assert theme_root == app and _SCHEMA
web = AppearanceRegistry()
assert web.root == app / 'appearance'
assert 'neko' in web.templates and not web.errors
source, filename, _ = PackageLoader(web).get_source(None, '@host/appearance_assets.html')
assert source and Path(filename) == app / 'templates/appearance_assets.html'
assert NativeThemeRegistry().themes['neko'].path.is_relative_to(app / 'appearance')
assert Localizations().root == app / 'locales'
assert PluginManager().root == app / 'plugins'
custom = temporary / 'external theme packages'
custom.mkdir()
assert AppearanceRegistry(custom).root == custom
assert 'neko' in AppearanceRegistry(custom).templates
assert NativeThemeRegistry(custom).root == custom
assert PluginManager(root=custom).root == custom
from flask import Flask
flask = Flask('resource_probe')
with flask.test_request_context('/'):
    response = static_asset('resource-probe.txt')
    response.direct_passthrough = False
    assert response.get_data() == b'bundled resource'
    response.close()
''')

    def test_factory_keeps_user_data_and_native_helper_separate_after_relocation(self):
        self.run_relocated(r'''
import sys
from pathlib import Path
app, temporary = map(Path, sys.argv[1:])
sys.path[:0] = [str(app / 'src'), str(app)]
from scriptneko import create_app
data = temporary / 'Separate user data żółw'
application = create_app(data, environ={}, testing=True)
runtime = application.extensions['scriptneko']
try:
    import plugins
    assert Path(plugins.__file__) == app / 'plugins/__init__.py'
    assert runtime.paths.root == data
    assert runtime.localization.root == app / 'locales'
    assert runtime.appearance.root == app / 'appearance'
    assert runtime.plugins.root == app / 'plugins'
    assert runtime.plugins.install_root == data / 'plugins'
    assert runtime.native_launcher.helper == app / 'native_overlay.py'
    assert runtime.native_launcher.data_root == data
    response = application.test_client().get('/static/resource-probe.txt')
    assert response.status_code == 200 and response.data == b'bundled resource'
    response.close()
    assert data.is_dir() and (data / 'config.json').is_file()
    assert not (app / 'config.json').exists()
    assert not (app / 'translator.db').exists()
    assert not (Path.cwd() / 'wrong data').exists()
finally:
    runtime.close()
''')


if __name__ == '__main__':
    unittest.main()
