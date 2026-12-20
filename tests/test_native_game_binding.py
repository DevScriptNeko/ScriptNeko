"""Frozen native import lineage, using generated metadata without application I/O."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import unittest

from scriptneko.adapters.native_game_binding import validate_import_binding, validate_project_context
from scriptneko.game_assets.workspace import WorkspaceResult, validate_workspace_manifest
from scriptneko.project_packages.native_game_assets import validate_context
from scriptneko.sdk import (CodecRef, GameAssetError, GameAssetRule, GameProfile,
                           GameSource, NativePackageContext, profile_to_dict)


def binding_fixture():
    profile = profile_to_dict(GameProfile('fixture:binding', '1.0.0', 'Generated', 'Generated', 'Generated', (
        GameSource('raw.bin', CodecRef('fixture:raw', '1.0.0', {'member_name': 'raw.bin'}),
                   (GameAssetRule('*', 'passthrough'),)),)))
    manifest = dict(api_version=2, workspace_id='f' * 32, profile=profile,
        native_context=dict(source_locale='en', target_locale='pl'), native_export_supported=True,
        assets=[], sources=[dict(name='raw.bin',
            original_path='originals/' + sha256(b'raw.bin').hexdigest()[:16] + '.bin',
            sha256='a' * 64, size=1, archive=profile['sources'][0]['archive'])])
    validate_workspace_manifest(manifest)
    workspace = WorkspaceResult(Path('generated-no-I-O'), manifest)
    project = SimpleNamespace(id='generated-project', folder='Generated', metadata=dict(
        _game_assets_import='c' * 32, source_locale='en', target_locale='pl'))
    job = dict(import_id='c' * 32, kind='import', project=dict(id=project.id, folder=project.folder),
        profile=profile, intent=dict(folder=project.folder, profile_id=profile['profile_id'],
            profile_version=profile['version'], source_locale='en', target_locale='pl',
            import_kinds=['dialogue', 'image'], sources=['raw.bin'], files=[dict(name='raw.bin', size=1)]),
        inspection=dict(import_kinds=['dialogue', 'image'], dialogue=0, image=0),
        input_fingerprints={'raw.bin': dict(sha256='a' * 64, size=1)})
    return job, workspace, project


class NativeGameBindingTests(unittest.TestCase):
    def assert_lineage(self, job, workspace, project):
        before = deepcopy((job, workspace.manifest, project.metadata))
        with self.assertRaises(GameAssetError) as raised:
            validate_import_binding(job, workspace, project)
        self.assertEqual(raised.exception.code, 'lineage')
        self.assertEqual(before, (job, workspace.manifest, project.metadata))

    def test_complete_one_byte_binding_accepts_and_malformed_names_are_controlled(self):
        job, workspace, project = binding_fixture()
        self.assertEqual(validate_import_binding(job, workspace, project), NativePackageContext('en', 'pl'))
        for value in (None, 'raw.bin', [], ['raw.bin', 'raw.bin'], [{}], [[]], [1], [None]):
            with self.subTest(sources=value):
                altered = deepcopy(job)
                altered['intent']['sources'] = value
                self.assert_lineage(altered, workspace, project)

    def test_manifest_scope_must_match_frozen_intent_even_without_editable_assets(self):
        job, workspace, project = binding_fixture()
        for kinds in (['dialogue'], ['image']):
            changed = deepcopy(workspace.manifest)
            changed['import_kinds'] = kinds
            validate_workspace_manifest(changed)
            self.assert_lineage(job, WorkspaceResult(workspace.root, changed), project)
            matching = deepcopy(job)
            matching['intent']['import_kinds'] = kinds
            matching['inspection']['import_kinds'] = kinds
            self.assertEqual(validate_import_binding(matching, WorkspaceResult(workspace.root, changed), project),
                             NativePackageContext('en', 'pl'))
            # A historical workspace without scope is ALL, even when it has no
            # records from which a caller might try to infer a narrower scope.
            self.assert_lineage(matching, workspace, project)
        self.assertNotIn('import_kinds', workspace.manifest)

    def test_received_files_and_hashes_authenticate_unfingerprinted_profile(self):
        job, workspace, project = binding_fixture()
        self.assertIsNone(job['profile']['sources'][0]['sha256'])
        changed = deepcopy(workspace.manifest)
        changed['sources'][0]['sha256'] = 'b' * 64
        validate_workspace_manifest(changed)
        self.assert_lineage(job, WorkspaceResult(workspace.root, changed), project)
        for section in ('files', 'input_fingerprints'):
            for value in (None, [], {}, 'invalid'):
                with self.subTest(section=section, value=value):
                    altered = deepcopy(job)
                    if section == 'files':
                        altered['intent']['files'] = value
                    else:
                        altered[section] = value
                    self.assert_lineage(altered, workspace, project)

    def test_numeric_equality_cannot_replace_exact_received_integer_sizes(self):
        job, workspace, project = binding_fixture()
        for location in ('files', 'input_fingerprints'):
            for value in (True, 1.0):
                with self.subTest(location=location, value=value, type=type(value).__name__):
                    altered = deepcopy(job)
                    descriptor = (altered['intent']['files'][0] if location == 'files'
                                  else altered['input_fingerprints']['raw.bin'])
                    descriptor['size'] = value
                    self.assertEqual(value, 1)  # Demonstrate the dictionary-equality hazard.
                    self.assert_lineage(altered, workspace, project)

    def test_project_and_workspace_pairs_cannot_change_or_acquire_defaults(self):
        job, workspace, project = binding_fixture()
        for metadata in (dict(source_locale='en', target_locale='de'), {}, None,
                         dict(source_locale='EN', target_locale='pl')):
            with self.subTest(metadata=metadata):
                with self.assertRaises(ValueError):
                    validate_context({'workspace': workspace.manifest}, metadata)
        validate_context({'workspace': workspace.manifest}, dict(source_locale='en', target_locale='pl'))
        for key, value in (('source_locale', 'ja'), ('target_locale', 'de')):
            with self.subTest(key=key):
                altered = deepcopy(project)
                altered.metadata[key] = value
                self.assert_lineage(job, workspace, altered)
        del project.metadata['source_locale']
        with self.assertRaises(GameAssetError) as raised:
            validate_project_context(job, project)
        self.assertEqual(raised.exception.code, 'lineage')


if __name__ == '__main__':
    unittest.main()
