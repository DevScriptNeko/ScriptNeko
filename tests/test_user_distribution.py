"""User projection stays small while backup retains the complete source capsule."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from source_snapshot import (CLOCKWORK_PATCHER_BINDING, CLOCKWORK_PATCHER_RESOURCES,
                             DISTANT_PATCHER_BINDING, DISTANT_PATCHER_RESOURCES,
                             create, installed_source_files, restore, source_files)
from user_distribution import projection, projection_manifest, SOURCE_ARCHIVE_NAME


class UserDistributionTests(unittest.TestCase):
    def test_native_patch_catalogues_reach_the_runnable_package(self):
        root = Path(__file__).resolve().parents[1]
        selected = {path.relative_to(root).as_posix(): '0'*64 for path in source_files(root)}
        projected = projection(root, selected)
        for path in (
            'src/scriptneko/adapters/caffeine_side_mask_routes.json',
            'src/scriptneko/adapters/ciconia_prepared_mpeg_catalogue.json',
            'src/scriptneko/adapters/kunado_wmv_catalog.json',
            'src/scriptneko/adapters/oxenfree_prepared_cube_catalogue.json',
            'src/scriptneko/adapters/tokyo_babel_mpeg_scope.json',
            'src/scriptneko/adapters/umineko_answers_mpeg_extents.json',
            'src/scriptneko/adapters/wee3_original_mpeg_extents.json',
            'src/scriptneko/game_patches/dr2_movie_catalog.json',
        ):
            with self.subTest(path=path):
                self.assertEqual(projected.get(path), path)

    def test_user_docs_are_mapped_and_internal_material_is_not_installed(self):
        names = ['app.py', 'README.md', 'SOURCE.txt', 'source-manifest.json',
                 'tools/distribution/SOURCE.txt', 'tools/distribution/README-APP.md',
                 'tests/test_example.py', 'tests/fixture.json', 'docs/example.d.ts',
                 'illustrated/build.py', 'illustrated/screens/welcome.png',
                 'docs/development/design.md', 'docs/security/audit.md', 'docs/adr/001.md',
                 'docs/en/README.md', 'docs/site/_source/design.html',
                 'docs/user-site/index.html', 'docs/user-site/assets/site.css',
                 'docs/user-site/examples/moon-archive.json', 'docs/user-site/assets/screens/shared-sign-in.png',
                 'docs/user-site/notices/LICENSE.txt', 'docs/user-site/build.json',
                 'docs/licenses/ASSETS.md', 'docs/licenses/assets.json',
                 'docs/licenses/OLD_AUDIT.json']
        result = projection(None, dict.fromkeys(names, '0'*64))
        self.assertEqual(result['docs/site/index.html'], 'docs/user-site/index.html')
        self.assertEqual(result['SOURCE.txt'], 'tools/distribution/SOURCE.txt')
        self.assertEqual(result['README.md'], 'tools/distribution/README-APP.md')
        self.assertEqual({name for name in result if name.startswith('docs/')}, {
            'docs/site/index.html', 'docs/site/assets/site.css', 'docs/site/notices/LICENSE.txt',
            'docs/site/examples/moon-archive.json', 'docs/site/assets/screens/shared-sign-in.png',
            'docs/licenses/ASSETS.md', 'docs/licenses/assets.json'})
        self.assertFalse(any(name.startswith('tests/') for name in result))
        self.assertFalse(any(name.startswith('illustrated/') for name in result))
        self.assertNotIn('source-manifest.json', result)

    def test_full_manual_does_not_silently_replace_missing_user_manual(self):
        with self.assertRaises(ValueError):
            projection(None, dict.fromkeys(['docs/en/README.md', 'docs/site/index.html'], '0'*64))
        self.assertEqual(projection(None, {'app.py': '0'*64}), {'app.py': 'app.py'})

    def test_user_output_cannot_hide_internal_exports_or_recursive_source(self):
        for name in ['docs/user-site/_source/a.html', 'docs/user-site/development/a.html',
                     'docs/user-site/downloads/manual-source.zip', SOURCE_ARCHIVE_NAME,
                     SOURCE_ARCHIVE_NAME + '/child.py']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                projection(None, {name: '0'*64})

    def test_unsafe_or_private_paths_are_rejected(self):
        for name in ['../secret', '/absolute', 'C:/secret', 'a\\b', 'a//b',
                     'a/./b', 'x\x00y', 'config.json', '.env', '.env.local', '.git/objects/a']:
            with self.subTest(name=name), self.assertRaises(ValueError):
                projection(None, {name: '0'*64})

    def test_flat_runtime_manifest_keeps_source_archive_in_backup_and_restore(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / 'runtime'
            root.mkdir()
            (root/'app.py').write_bytes(b'print("fixture")\n')
            (root/SOURCE_ARCHIVE_NAME).write_bytes(b'synthetic source capsule')
            (root/'config.json').write_bytes(b'{"private":true}')
            raw = projection_manifest(['app.py'])
            (root/'source-manifest.json').write_bytes(raw)
            self.assertEqual(raw, projection_manifest(reversed(['app.py'])))
            self.assertEqual(json.loads(raw)['trees'], {})
            selected = {p.relative_to(root).as_posix() for p in source_files(root)}
            self.assertEqual(selected, {'app.py', 'source-manifest.json', SOURCE_ARCHIVE_NAME})
            checkpoint = Path(temporary) / 'checkpoint.zip'
            create(checkpoint, root)
            restored = Path(temporary) / 'restored'
            restore(checkpoint, restored)
            self.assertEqual((restored/SOURCE_ARCHIVE_NAME).read_bytes(), (root/SOURCE_ARCHIVE_NAME).read_bytes())
            self.assertFalse((restored/'config.json').exists())
            with self.assertRaises(ValueError):
                projection_manifest(['tests/fixture.py'])

    def test_clockwork_stock_copy_projection_requires_its_own_binding(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = root / 'source-manifest.json'
            manifest.write_text('{"files":[],"trees":{}}', encoding='utf-8')
            distant = DISTANT_PATCHER_RESOURCES | {DISTANT_PATCHER_BINDING}
            clockwork = CLOCKWORK_PATCHER_RESOURCES | {CLOCKWORK_PATCHER_BINDING}
            for name in (distant | clockwork) - {CLOCKWORK_PATCHER_BINDING}:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b'projection fixture')
            self.assertEqual(source_files(root), [])
            with self.assertRaisesRegex(ValueError, 'Missing or linked optional installer file'):
                source_files(root, include_distant_patcher=True)
            (root / CLOCKWORK_PATCHER_BINDING).write_bytes(b'projection fixture')
            selected = {p.relative_to(root).as_posix() for p in source_files(root, include_distant_patcher=True)}
            self.assertEqual(selected, distant | clockwork)
            (root / SOURCE_ARCHIVE_NAME).write_bytes(b'source fixture')
            manifest.write_bytes(projection_manifest(clockwork - {CLOCKWORK_PATCHER_BINDING}))
            with self.assertRaisesRegex(ValueError, 'incomplete optional installer'):
                installed_source_files(root)
            manifest.write_bytes(projection_manifest(clockwork))
            installed = {p.relative_to(root).as_posix() for p in installed_source_files(root)}
            self.assertEqual(installed, clockwork | {SOURCE_ARCHIVE_NAME, manifest.name})
            checkpoint = root / 'checkpoint.zip'
            restored = root / 'restored'
            self.assertEqual(create(checkpoint, root), len(installed))
            self.assertEqual(restore(checkpoint, restored), len(installed))
            for name in clockwork:
                self.assertEqual((restored / name).read_bytes(), (root / name).read_bytes())


if __name__ == '__main__':
    unittest.main()
