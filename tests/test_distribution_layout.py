"""Compact distribution verifies one shared source, even after relocation."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from build_release import build
from distribution_layout import APPLICATION_ROOT, TEMPLATES, safe_name, validate_names, verify_package
from source_archive import ARCHIVE_NAME, SourceArchive
from source_snapshot import restore as restore_source
from user_distribution import projection, projection_manifest


class DistributionLayoutTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='owned-distribution-')
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.source = self.work / 'source'
        self.source.mkdir()
        self.names = {
            'app.py': 'print("owned fixture")\n',
            'Start.ps1': '# owned inner launcher\n',
            'Start.sh': '#!/bin/sh\n# owned inner launcher\n',
            'Install.ps1': '# owned installer\n',
            'uv.lock': '# owned lock fixture\n',
            'pyproject.toml': '[project]\nname="owned-fixture"\nversion="1.2.3"\n',
            'LICENSE': 'Owned synthetic license fixture\n',
            'tools/owned.py': '# editable source\n',
        }
        self.names.update({source: '# owned root ' + name + '\n' for name, source in TEMPLATES.items()})
        for name, content in self.names.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8')
        self.manifest = {'files': [*self.names, 'source-manifest.json'], 'trees': {}}
        self.save_source_manifest()
        # Unlisted workspace files must never appear in the distribution.
        (self.source / 'config.json').write_text('{"secret":"never-copy"}', encoding='utf-8')
        (self.source / '.artifacts').mkdir()
        (self.source / '.artifacts/private.txt').write_text('never-copy', encoding='utf-8')

    def save_source_manifest(self):
        (self.source / 'source-manifest.json').write_text(json.dumps(self.manifest), encoding='utf-8')

    def package(self):
        target = self.work / 'ScriptNeko.zip'
        result = build(target, self.source)
        extracted = self.work / 'Zażółć folder with spaces'
        with zipfile.ZipFile(target) as archive:
            archive.extractall(extracted)
        return extracted, target, result

    def outer(self, package):
        return json.loads((package / 'RELEASE.json').read_text(encoding='utf-8'))

    def write_outer(self, package, manifest):
        (package / 'RELEASE.json').write_text(json.dumps(manifest), encoding='utf-8')

    def rewrite_inner(self, package, inner):
        raw = json.dumps(inner).encode()
        (package / APPLICATION_ROOT / 'RELEASE.json').write_bytes(raw)
        outer = self.outer(package)
        outer['files'].update({APPLICATION_ROOT + '/' + name: value for name, value in inner['files'].items()})
        outer['files'][APPLICATION_ROOT + '/RELEASE.json'] = hashlib.sha256(raw).hexdigest()
        outer['application_manifest_sha256'] = outer['files'][APPLICATION_ROOT + '/RELEASE.json']
        self.write_outer(package, outer)
        return outer

    def test_installed_receipt_verifies_both_layers_and_stages_only_its_own_suites(self):
        import verify_installation as receipt
        for name in (*receipt.ACCEPTANCE_FILES, 'other.py'):
            source = self.source / 'tests' / name
            source.parent.mkdir(exist_ok=True)
            source.write_bytes(name.encode())
            self.manifest['files'].append('tests/' + name)
        self.save_source_manifest()
        package, _, _ = self.package()
        app = package / APPLICATION_ROOT
        staged = self.work / 'checks'
        result = receipt.verify_package(app, tests=staged)
        self.assertEqual(result['layout'], 'compact')
        self.assertFalse((app / 'tests').exists())
        self.assertEqual({p.name: p.read_bytes() for p in staged.iterdir()},
                         {name: name.encode() for name in receipt.ACCEPTANCE_FILES})
        self.assertEqual(receipt.verify_package(app), result)
        (package / 'Start.ps1').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            receipt.verify_package(app, tests=self.work / 'changed')
        self.assertFalse((self.work / 'changed').exists())

    def test_acceptance_rejects_missing_suite_even_if_local_test_exists(self):
        import verify_installation as receipt
        package, _, _ = self.package()
        app = package / APPLICATION_ROOT
        (app / 'tests').mkdir()
        (app / 'tests/test_operations.py').write_bytes(b'not verified')
        with self.assertRaises(ValueError):
            receipt.verify_package(app, tests=self.work / 'unavailable')

    def test_compact_default_has_runnable_projection_and_complete_editable_source(self):
        package, archive_path, built = self.package()
        result = verify_package(package, require_pristine=True)
        self.assertEqual(result['version'], '1.2.3')
        self.assertEqual(result['distribution'], 'online-source-bootstrap')
        self.assertEqual(result['application_root'], 'system/app')
        self.assertEqual(result['files'], built['files'])
        self.assertEqual({path.name for path in package.iterdir()},
                         {'Start.ps1', 'Install.ps1', 'Start.sh', 'README.txt', 'SOURCE.txt',
                          'LICENSE', 'RELEASE.json', 'system'})
        inner = json.loads((package / APPLICATION_ROOT / 'RELEASE.json').read_bytes())
        self.assertEqual(self.outer(package)['format'], 3)
        self.assertEqual(inner['format'], 2)
        with SourceArchive(package / APPLICATION_ROOT / ARCHIVE_NAME, inner['source_delivery']) as source:
            selected = projection(None, source.files)
            for name, original in selected.items():
                self.assertEqual((self.source / original).read_bytes(), (package / APPLICATION_ROOT / name).read_bytes())
            self.assertEqual(source.read('source-manifest.json'), (self.source / 'source-manifest.json').read_bytes())
            self.assertEqual((package / APPLICATION_ROOT / 'source-manifest.json').read_bytes(), projection_manifest(selected))
            self.assertEqual(result['source_files'], len(self.manifest['files']))
        with zipfile.ZipFile(archive_path) as archive:
            outer = self.outer(package)
            self.assertEqual(set(archive.namelist()), set(outer['files']) | {'RELEASE.json'})
            self.assertFalse(any('never-copy' in archive.read(name).decode('utf-8', 'ignore')
                                 for name in archive.namelist()))
            self.assertEqual(archive.getinfo('Start.sh').external_attr >> 16 & 0o777, 0o755)
            self.assertFalse(any(name.endswith('.exe') for name in archive.namelist()))

    def test_deterministic_and_relocated_package_preserves_manifest_identity(self):
        package, one, _ = self.package()
        before = verify_package(package, require_pristine=True)
        for name in self.manifest['files']:
            os.utime(self.source / name, (12345678, 12345678))
        two = self.work / 'other.zip'
        build(two, self.source)
        self.assertEqual(one.read_bytes(), two.read_bytes())
        moved = self.work / 'Nowe miejsce Łódź' / 'ScriptNeko'
        moved.parent.mkdir()
        shutil.move(str(package), str(moved))
        self.assertEqual(verify_package(moved, require_pristine=True), before)

    def test_source_layout_remains_explicit_for_development_tools(self):
        archive = self.work / 'source.zip'
        build(archive, self.source, layout='source')
        with zipfile.ZipFile(archive) as package:
            self.assertIn('app.py', package.namelist())
            self.assertNotIn('system/app/app.py', package.namelist())
            self.assertEqual(json.loads(package.read('RELEASE.json'))['format'], 1)

    def test_compact_hides_internal_docs_and_tests_without_losing_their_source(self):
        retained = {'tests/test_owned.py': b'# source test\n',
                    'docs/development/INTERNAL.md': b'# developer instructions\n',
                    'docs/security/REVIEW.md': b'# source review\n',
                    'docs/owned.d.ts': b'export type Owned = string;\n',
                    'docs/user-site/index.html': b'<h1>User manual</h1>\n'}
        for name, raw in retained.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.manifest['files'].extend(retained)
        self.save_source_manifest()
        package, _, _ = self.package()
        app = package / APPLICATION_ROOT
        self.assertFalse((app / 'tests').exists())
        self.assertFalse((app / 'docs/development').exists())
        self.assertFalse((app / 'docs/security').exists())
        self.assertFalse((app / 'docs/owned.d.ts').exists())
        self.assertEqual((app / 'docs/site/index.html').read_bytes(), retained['docs/user-site/index.html'])
        inner = json.loads((app / 'RELEASE.json').read_bytes())
        with SourceArchive(app / ARCHIVE_NAME, inner['source_delivery']) as source:
            for name, raw in retained.items():
                self.assertEqual(source.read(name), raw)
        self.assertEqual(verify_package(package, require_pristine=True)['version'], '1.2.3')

    def test_legacy_compact_two_one_remains_readable(self):
        modern, _, _ = self.package()
        legacy = self.work / 'legacy'
        app = legacy / APPLICATION_ROOT
        inner_new = json.loads((modern / APPLICATION_ROOT / 'RELEASE.json').read_bytes())
        with SourceArchive(modern / APPLICATION_ROOT / ARCHIVE_NAME, inner_new['source_delivery']) as source:
            hashes = dict(source.files)
        restore_source(modern / APPLICATION_ROOT / ARCHIVE_NAME, app)
        inner_raw = json.dumps(dict(format=1, version='1.2.3', distribution='online-source-bootstrap', files=hashes)).encode()
        (app / 'RELEASE.json').write_bytes(inner_raw)
        files = {APPLICATION_ROOT + '/' + name: value for name, value in hashes.items()}
        files[APPLICATION_ROOT + '/RELEASE.json'] = hashlib.sha256(inner_raw).hexdigest()
        for name, source in {'LICENSE': 'LICENSE', **TEMPLATES}.items():
            raw = (self.source / source).read_bytes()
            (legacy / name).write_bytes(raw)
            files[name] = hashlib.sha256(raw).hexdigest()
        outer = dict(format=2, version='1.2.3', distribution='online-source-bootstrap', layout='compact',
                     application_root=APPLICATION_ROOT, application_manifest=APPLICATION_ROOT + '/RELEASE.json',
                     application_manifest_sha256=files[APPLICATION_ROOT + '/RELEASE.json'], files=files)
        self.write_outer(legacy, outer)
        self.assertEqual(verify_package(legacy, require_pristine=True)['source_files'], len(hashes))

    def test_installed_readme_and_source_notes_use_user_aliases_but_archive_keeps_originals(self):
        originals = {'README.md': b'# Developer source overview\n', 'SOURCE.txt': b'Original complete source instructions\n',
                     'tools/distribution/README-APP.md': b'# User manual\n[Manual](docs/site/index.html)\n'}
        for name, raw in originals.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.manifest['files'].extend(originals)
        self.save_source_manifest()
        package, _, _ = self.package()
        app = package / APPLICATION_ROOT
        self.assertEqual((app / 'README.md').read_bytes(), originals['tools/distribution/README-APP.md'])
        self.assertEqual((app / 'SOURCE.txt').read_bytes(), (self.source / TEMPLATES['SOURCE.txt']).read_bytes())
        inner = json.loads((app / 'RELEASE.json').read_bytes())
        with SourceArchive(app / ARCHIVE_NAME, inner['source_delivery']) as source:
            self.assertEqual(source.read('README.md'), originals['README.md'])
            self.assertEqual(source.read('SOURCE.txt'), originals['SOURCE.txt'])
        verify_package(package, require_pristine=True)

    def test_source_archive_delivery_cannot_be_downgraded_to_legacy_format(self):
        package, _, _ = self.package()
        outer = self.outer(package)
        outer['format'] = 2
        app = package / APPLICATION_ROOT
        inner = json.loads((app / 'RELEASE.json').read_bytes())
        inner['format'] = 1
        raw = json.dumps(inner).encode()
        (app / 'RELEASE.json').write_bytes(raw)
        outer['files'][APPLICATION_ROOT + '/RELEASE.json'] = hashlib.sha256(raw).hexdigest()
        outer['application_manifest_sha256'] = outer['files'][APPLICATION_ROOT + '/RELEASE.json']
        self.write_outer(package, outer)
        with self.assertRaisesRegex(ValueError, 'new distribution format'):
            verify_package(package)

    def test_reserved_capsule_cannot_bypass_verification_by_stripping_delivery_metadata(self):
        package, _, _ = self.package()
        inner = json.loads((package / APPLICATION_ROOT / 'RELEASE.json').read_bytes())
        inner['format'] = 1
        del inner['source_delivery'], inner['source_material']
        outer = self.rewrite_inner(package, inner)
        outer['format'] = 2
        del outer['source_delivery'], outer['source_material']
        self.write_outer(package, outer)
        with self.assertRaisesRegex(ValueError, 'new distribution format'):
            verify_package(package)

    def test_new_format_requires_paired_archive_metadata(self):
        package, _, _ = self.package()
        inner = json.loads((package / APPLICATION_ROOT / 'RELEASE.json').read_bytes())
        inner['source_delivery']['source_files'] += 1
        self.rewrite_inner(package, inner)
        with self.assertRaisesRegex(ValueError, 'metadata differs'):
            verify_package(package)

    def test_new_format_requires_source_material_field_even_when_gate_is_not_applicable(self):
        package, _, _ = self.package()
        inner = json.loads((package / APPLICATION_ROOT / 'RELEASE.json').read_bytes())
        del inner['source_material']
        outer = self.rewrite_inner(package, inner)
        del outer['source_material']
        self.write_outer(package, outer)
        with self.assertRaisesRegex(ValueError, 'metadata differs'):
            verify_package(package)

    def test_coherent_outer_hashes_do_not_authorize_tests_in_the_runtime_projection(self):
        package, _, _ = self.package()
        app = package / APPLICATION_ROOT
        (app / 'tests').mkdir()
        raw = b'# unexpected installed test\n'
        (app / 'tests/test_unexpected.py').write_bytes(raw)
        inner = json.loads((app / 'RELEASE.json').read_bytes())
        inner['files']['tests/test_unexpected.py'] = hashlib.sha256(raw).hexdigest()
        self.rewrite_inner(package, inner)
        with self.assertRaisesRegex(ValueError, 'exact source projection'):
            verify_package(package)

    def test_future_filter_cannot_drop_runtime_patcher_source_in_builder_or_verifier(self):
        added = {'src/scriptneko/game_patches/source_delivery.py': b"SOURCE_FILES = ('docs/licenses/ASSETS.md',)\n",
                 'docs/licenses/ASSETS.md': b'# owned patcher build input\n'}
        for name, raw in added.items():
            path = self.source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        self.manifest['files'].extend(added)
        self.save_source_manifest()

        def filtered(root, hashes):
            result = projection(root, hashes)
            del result['docs/licenses/ASSETS.md']
            return result

        destination = self.work / 'must not publish.zip'
        # This miniature declaration tests the runtime closure guard; it is not
        # a complete ScriptNeko licensing/build fixture for the separate gate.
        with patch('build_release.verify_materials', return_value=None):
            with patch('build_release.projection', side_effect=filtered):
                with self.assertRaisesRegex(ValueError, 'exact patcher source closure'):
                    build(destination, self.source)
            self.assertFalse(destination.exists())
            package, _, _ = self.package()
        with patch('user_distribution.projection', side_effect=filtered):
            with self.assertRaisesRegex(ValueError, 'exact patcher source closure'):
                verify_package(package)

    def test_coherent_manifest_hashes_do_not_authorize_a_broader_recovery_inventory(self):
        package, _, _ = self.package()
        app = package / APPLICATION_ROOT
        manifest = json.loads((app / 'source-manifest.json').read_bytes())
        manifest['trees'] = {'tests': ['.py']}
        raw = json.dumps(manifest).encode()
        (app / 'source-manifest.json').write_bytes(raw)
        inner = json.loads((app / 'RELEASE.json').read_bytes())
        inner['files']['source-manifest.json'] = hashlib.sha256(raw).hexdigest()
        self.rewrite_inner(package, inner)
        with self.assertRaisesRegex(ValueError, 'exact source projection'):
            verify_package(package)

    def test_outer_archive_checksum_does_not_replace_nested_source_verification(self):
        package, _, _ = self.package()
        app = package / APPLICATION_ROOT
        capsule = app / ARCHIVE_NAME
        with zipfile.ZipFile(capsule) as archive:
            contents = {name: archive.read(name) for name in archive.namelist()}
        contents['tools/owned.py'] = b'# changed preferred source\n'
        with zipfile.ZipFile(capsule, 'w') as archive:
            for name, raw in contents.items():
                archive.writestr(name, raw)
        inner = json.loads((app / 'RELEASE.json').read_bytes())
        inner['files'][ARCHIVE_NAME] = hashlib.sha256(capsule.read_bytes()).hexdigest()
        self.rewrite_inner(package, inner)
        with self.assertRaisesRegex(ValueError, 'Source archive member changed'):
            verify_package(package)

    def test_changed_application_or_wrapper_fails_verification(self):
        package, _, _ = self.package()
        for name in ('Start.ps1', APPLICATION_ROOT + '/app.py'):
            with self.subTest(name=name):
                path = package / name
                original = path.read_bytes()
                path.write_bytes(b'changed bytes')
                with self.assertRaisesRegex(ValueError, 'contents changed'):
                    verify_package(package)
                path.write_bytes(original)

    def test_changed_version_cannot_claim_another_application(self):
        package, _, _ = self.package()
        manifest = self.outer(package)
        manifest['version'] = '9.0'
        self.write_outer(package, manifest)
        with self.assertRaisesRegex(ValueError, 'Application release differs'):
            verify_package(package)

    def test_inner_and_outer_file_sets_must_match(self):
        package, _, _ = self.package()
        manifest = self.outer(package)
        del manifest['files'][APPLICATION_ROOT + '/app.py']
        self.write_outer(package, manifest)
        with self.assertRaisesRegex(ValueError, 'manifests disagree'):
            verify_package(package)

    def test_wrapper_hash_cannot_differ_from_editable_template(self):
        package, _, _ = self.package()
        changed = b'another wrapper'
        (package / 'Start.ps1').write_bytes(changed)
        manifest = self.outer(package)
        manifest['files']['Start.ps1'] = hashlib.sha256(changed).hexdigest()
        self.write_outer(package, manifest)
        with self.assertRaisesRegex(ValueError, 'source template'):
            verify_package(package)

    def test_invalid_manifest_path_and_case_collision_fail_before_file_read(self):
        package, _, _ = self.package()
        original = self.outer(package)
        for name in ('../private', 'system/app/../../private', 'C:/private', '/private', 'system\\app.py',
                     'system//app.py', 'system/app./file', 'system/app/NUL.txt', 'START.PS1'):
            with self.subTest(name=name):
                manifest = json.loads(json.dumps(original))
                manifest['files'][name] = 'a' * 64
                self.write_outer(package, manifest)
                with self.assertRaises(ValueError):
                    verify_package(package)

    def test_duplicate_manifest_keys_are_rejected(self):
        package, _, _ = self.package()
        raw = (package / 'RELEASE.json').read_text(encoding='utf-8')
        (package / 'RELEASE.json').write_text('{"format": 2,' + raw[1:], encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            verify_package(package)

    def test_pristine_check_rejects_unlisted_files_but_installed_check_allows_environment(self):
        package, _, _ = self.package()
        (package / APPLICATION_ROOT / '.venv').mkdir()
        (package / APPLICATION_ROOT / '.venv/local-runtime').write_text('created by installer')
        self.assertEqual(verify_package(package)['version'], '1.2.3')
        with self.assertRaisesRegex(ValueError, 'Unlisted'):
            verify_package(package, require_pristine=True)

    def test_compact_requires_all_allowlisted_wrapper_sources(self):
        self.manifest['files'].remove('tools/distribution/README.txt')
        self.save_source_manifest()
        destination = self.work / 'failed.zip'
        with self.assertRaisesRegex(ValueError, 'Missing compact distribution source'):
            build(destination, self.source)
        self.assertFalse(destination.exists())

    def test_mutation_after_gate_does_not_publish_partial_archive(self):
        def mutate(*args):
            (self.source / 'tools/distribution/README.txt').write_bytes(b'mutated source')

        destination = self.work / 'failed.zip'
        with patch('build_release.verify_materials', side_effect=mutate):
            with self.assertRaisesRegex(ValueError, 'Source changed'):
                build(destination, self.source)
        self.assertFalse(destination.exists())

    def test_symlinked_application_directory_is_rejected(self):
        package, _, _ = self.package()
        app = package / APPLICATION_ROOT
        moved = package / 'owned-app'
        app.rename(moved)
        try:
            app.symlink_to(moved, target_is_directory=True)
        except OSError:
            self.skipTest('Creating directory symlinks is not available')
        with self.assertRaisesRegex(ValueError, 'links'):
            verify_package(package)

    def test_unknown_layout_and_existing_destination_are_not_modified(self):
        destination = self.work / 'existing.zip'
        destination.write_bytes(b'preserve existing')
        with self.assertRaises(FileExistsError):
            build(destination, self.source)
        with self.assertRaises(ValueError):
            build(self.work / 'invalid.zip', self.source, layout='offline')
        self.assertEqual(destination.read_bytes(), b'preserve existing')

    def test_portable_names_reject_ambiguous_components(self):
        for name in ('', '.', '..', './x', 'x/', 'x//y', 'x/../y', 'COM1', 'x/a?b', 'x/a\x00b'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                safe_name(name)

    def test_name_validation_rejects_file_parent_conflicts_in_either_order(self):
        for names in (['a', 'a/b'], ['one/two', 'one/two/three'], ['a', 'A/b']):
            for ordered in (names, list(reversed(names))):
                with self.subTest(names=ordered), self.assertRaises(ValueError):
                    validate_names(ordered)

    def test_name_validation_rejects_inconsistent_directory_case_in_either_order(self):
        for names in (['Foo/one', 'foo/two'], ['top/Foo/one', 'top/foo/two'],
                      ['Foo/one', 'FOO/two'], ['top/a', 'TOP/b']):
            for ordered in (names, list(reversed(names))):
                with self.subTest(names=ordered), self.assertRaisesRegex(ValueError, 'components'):
                    validate_names(ordered)

    def test_name_validation_accepts_consistent_shared_directories(self):
        validate_names(['Foo/one', 'Foo/two', 'Foo/nested/one', 'other/nested/two'])


if __name__ == '__main__':
    unittest.main()
