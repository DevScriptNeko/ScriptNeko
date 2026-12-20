"""Native editable kinds are a frozen projection, never a lossy archive filter."""
from dataclasses import replace
from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as host
import test_game_asset_imports as intake_fixture
import test_game_asset_exports as export_fixture
import test_game_asset_workspace as workspace_fixture
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.import_scope import validate_import_kinds
from scriptneko.game_assets.workspace import export_workspace, inspect_sources
from scriptneko.services.edits import Actor

archive, png = workspace_fixture.archive, workspace_fixture.png


class NativeWorkspaceScopeTests(TestCase):
    setUp = workspace_fixture.WorkspaceTests.setUp
    streams = workspace_fixture.WorkspaceTests.streams
    create = workspace_fixture.WorkspaceTests.create

    def test_dialogue_only_does_not_read_or_decode_images_and_noop_retains_both_archives(self):
        original = self.registry.read_member

        def read(source_id, source, index, key, output, config, **options):
            member = next(member for member in index.members if member.key == key)
            self.assertFalse(member.name.endswith('.hg3'), 'Unselected image was read during import')
            return original(source_id, source, index, key, output, config, **options)

        with (patch.object(self.registry, 'read_member', side_effect=read),
              patch.object(self.registry, 'decode', side_effect=AssertionError('Unselected image was decoded')),
              patch.object(self.registry, 'validate_image_config', side_effect=AssertionError('Unselected image config was required'))):
            workspace = self.create(import_kinds=['dialogue'])
        self.assertEqual({asset['kind'] for asset in workspace.manifest['assets']}, {'dialogue'})
        self.assertEqual(workspace.manifest['import_kinds'], ['dialogue'])
        self.assertEqual({source['name'] for source in workspace.manifest['sources']}, set(self.inputs))
        exported = export_workspace(workspace.root, self.root / 'delivery', self.registry, self.formats, reserve_bytes=0)
        for name, raw in self.inputs.items():
            self.assertEqual((exported.root / name).read_bytes(), raw)

    def test_image_only_skips_document_codec_and_changed_image_preserves_every_other_member(self):
        self.inputs = {'mixed.int': archive({'script.cst': self.native_text, 'hero.hg3': png('red'), 'opaque.bin': b'opaque'})}
        first, second = self.profile.sources
        self.profile = replace(self.profile, sources=(replace(first, name='mixed.int', sha256=sha256(self.inputs['mixed.int']).hexdigest(),
                                                            rules=first.rules + second.rules[:-1]),))
        with patch.object(self.formats, 'get', side_effect=AssertionError('Unselected dialogue codec was resolved')):
            workspace = self.create(import_kinds=['image'])
            self.assertEqual({asset['kind'] for asset in workspace.manifest['assets']}, {'image'})
            self.assertEqual(workspace.manifest['import_kinds'], ['image'])
            noop = export_workspace(workspace.root, self.root / 'noop', self.registry, self.formats, reserve_bytes=0)
            self.assertEqual((noop.root / 'mixed.int').read_bytes(), self.inputs['mixed.int'])
            image = workspace.manifest['assets'][0]
            changed = export_workspace(workspace.root, self.root / 'changed', self.registry, self.formats,
                                       image_replacements={image['frames'][0]['image_path']: png('blue')}, reserve_bytes=0)
        members = {name: bytes.fromhex(value) for name, value in json.loads((changed.root / 'mixed.int').read_bytes()).items()}
        self.assertEqual(members['hero.hg3'], png('blue'))
        self.assertEqual(members['script.cst'], self.native_text)
        self.assertEqual(members['opaque.bin'], b'opaque')
        with self.assertRaises(GameAssetError) as error:
            export_workspace(workspace.root, self.root / 'forbidden', self.registry, self.formats,
                             document_replacements={'documents/unknown/script.cst': self.native_text}, reserve_bytes=0)
        self.assertEqual(error.exception.code, 'unknown_replacement')
        self.assertFalse((self.root / 'forbidden').exists())

    def test_scope_validation_and_metadata_counts_are_canonical(self):
        with patch.object(self.registry, 'read_member', side_effect=AssertionError('Inspection extracted bytes')):
            inspection = inspect_sources(self.streams(), self.profile, self.registry, context=self.native_context,
                                         import_kinds=['image']).public()
        self.assertEqual(inspection['import_kinds'], ['image'])
        self.assertEqual((inspection['dialogue'], inspection['image'], inspection['passthrough']), (0, 1, 3))
        for value in ([], None, True, 'image', ['image', 'dialogue'], ['dialogue', 'dialogue'], ['other'], [1]):
            with self.subTest(value=value), self.assertRaises(GameAssetError):
                validate_import_kinds(value)


class NativeImportScopeHostTests(host.AppTestCase):
    setUp = intake_fixture.NativeImportTests.setUp
    post = intake_fixture.NativeImportTests.post
    ready = intake_fixture.NativeImportTests.ready
    wait_export = export_fixture.NativeExportTests.wait_export
    export = export_fixture.NativeExportTests.export

    def import_scope(self, kinds):
        self.values['import_kinds'] = kinds
        self.assertEqual(self.post().status_code, 202)
        result = self.ready()
        self.project_id = result['project']['id']
        return result

    def test_dialogue_only_publication_receipts_replay_and_complete_native_noop(self):
        with patch.object(self.runtime.game_assets, 'decode', side_effect=AssertionError('Image decoded in dialogue-only import')):
            result = self.import_scope(['dialogue'])
        self.assertEqual(result['import_kinds'], ['dialogue'])
        self.assertEqual(result['inspection']['import_kinds'], ['dialogue'])
        self.assertEqual((result['inspection']['dialogue'], result['inspection']['image']), (1, 0))
        self.assertEqual(len(result['files']), 1)
        self.assertEqual(self.runtime.project_graphics.page(Actor(1), self.project_id)['total'], 0)
        self.assertEqual(self.post().status_code, 200)
        for scope in (['image'], ['dialogue', 'image']):
            response = self.post(values=self.values | {'import_kinds': scope})
            self.assertEqual((response.status_code, response.json['code']), (409, 'conflict'))
        identity, exported = self.export()
        self.assertEqual({item['name'] for item in exported['outputs']}, set(self.inputs))
        for name, raw in self.inputs.items():
            path, _ = self.runtime.game_asset_exports.file(1, self.project_id, identity, name)
            self.assertEqual(path.read_bytes(), raw)
        response = self.client.get('/api/v1/projects/' + self.project_id + '/game-assets')
        self.assertEqual(response.json['import_kinds'], ['dialogue'])

    def test_images_only_creates_no_documents_or_recipes_and_is_ready_for_graphics_finalization(self):
        result = self.import_scope(['image'])
        self.assertEqual(result['files'], [])
        self.assertEqual(result['templates'], [])
        self.assertEqual((result['inspection']['dialogue'], result['inspection']['image']), (0, 1))
        self.assertTrue(self.service.graphics_only_ready(1, self.project_id))
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM documents WHERE project_id=?', (self.project_id,)).fetchone()[0], 0)
        self.assertEqual(self.runtime.project_graphics.page(Actor(1), self.project_id)['total'], 1)
        identity, exported = self.export()
        for name, raw in self.inputs.items():
            path, _ = self.runtime.game_asset_exports.file(1, self.project_id, identity, name)
            self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(exported['selection']['translated_units'], 0)

    def test_invalid_or_empty_scope_fails_before_allocating_any_operation(self):
        for scope in (None, [], True, 'image', ['image', 'dialogue'], ['dialogue', 'dialogue'], ['other'], [1]):
            with self.subTest(scope=scope):
                response = self.client.post('/api/v1/game-assets/imports', json=self.values | {'import_kinds': scope,
                                            'files': [{'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]})
                self.assertEqual((response.status_code, response.json['code']), (400, 'import_kinds'))
                self.assertFalse(self.service._directory(self.operation).exists())

    def test_omission_defaults_to_both_but_records_and_replay_are_explicit(self):
        self.assertEqual(self.post().status_code, 202)
        result = self.ready()
        self.assertEqual(result['import_kinds'], ['dialogue', 'image'])
        self.assertEqual(self.service._load(self.operation)['intent']['import_kinds'], ['dialogue', 'image'])
        self.assertEqual(self.post(values=self.values | {'import_kinds': ['dialogue', 'image']}).status_code, 200)

    def test_scope_change_during_export_invalidates_the_frozen_snapshot(self):
        self.import_scope(['image'])
        exporter = self.runtime.game_asset_exports
        capture = exporter._capture

        def change_after_capture(*args):
            snapshot = capture(*args)
            self.assertEqual(snapshot['import_kinds'], ['image'])
            job = self.service._load(self.operation)
            job['intent']['import_kinds'] = ['dialogue', 'image']
            job['inspection']['import_kinds'] = ['dialogue', 'image']
            self.service._save(job)
            return snapshot

        identity = uuid4().hex
        with patch.object(exporter, '_capture', side_effect=change_after_capture):
            exporter.prepare(1, self.project_id, identity, include_images=True)
            result = self.wait_export(identity, expected='failed')
        # This job mutation is still caught by the existing export witness
        # before another workspace binding check. No delivery is committed.
        self.assertEqual(result['error']['code'], 'conflict')
        self.assertEqual(result['outputs'], [])
        self.assertFalse((self.service._directory(identity) / 'delivery').exists())

    def test_a_workspace_kind_excluded_by_its_frozen_intent_cannot_be_exported(self):
        self.import_scope(['image'])
        job = self.service._load(self.operation)
        job['intent']['import_kinds'] = ['dialogue']
        job['inspection']['import_kinds'] = ['dialogue']
        self.service._save(job)
        identity = uuid4().hex
        with self.assertRaises(GameAssetError) as error:
            self.runtime.game_asset_exports.prepare(1, self.project_id, identity, include_images=True)
        self.assertEqual(error.exception.code, 'lineage')
        self.assertFalse(self.service._directory(identity).exists())

    def test_narrowing_manifest_scope_without_image_assets_cannot_bypass_frozen_intent(self):
        self.inputs['image.int'] = archive({'unrelated.bin': b'Owned opaque member'})
        self.profile = replace(self.profile, profile_id='fixture:no-image-members', sources=(
            self.profile.sources[0], replace(self.profile.sources[1], sha256=sha256(self.inputs['image.int']).hexdigest())))
        self.runtime.game_assets.register_game_profile(self.profile)
        self.values['profile_id'] = self.profile.profile_id
        result = self.import_scope(['dialogue', 'image'])
        self.assertEqual((result['inspection']['dialogue'], result['inspection']['image']), (1, 0))
        path = self.service._directory(self.operation) / 'workspace' / 'workspace.json'
        manifest = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual({asset['kind'] for asset in manifest['assets']}, {'dialogue'})
        manifest['import_kinds'] = ['dialogue']
        path.write_text(json.dumps(manifest), encoding='utf-8')
        identity = uuid4().hex
        # Counts, original hashes, publication mappings and profile all still
        # agree. The explicit manifest scope itself must be authenticated.
        with patch('scriptneko.game_assets.workspace.profile_capabilities', side_effect=AssertionError('Codec preflight reached')):
            with self.assertRaises(GameAssetError) as error:
                self.runtime.game_asset_exports.prepare(1, self.project_id, identity, include_images=True)
        self.assertEqual(error.exception.code, 'lineage')
        self.assertFalse(self.service._directory(identity).exists())

    def test_historical_import_scope_upgrade_is_metadata_only_and_idempotent(self):
        self.assertEqual(self.post().status_code, 202)
        self.ready()
        job = self.service._load(self.operation)
        del job['intent']['import_kinds']
        del job['inspection']['import_kinds']
        self.service._save(job)
        path = self.service._directory(self.operation) / 'workspace' / 'workspace.json'
        before = path.read_bytes()
        self.service._migrate_import_scopes()
        upgraded = self.service._load(self.operation)
        self.assertEqual(upgraded['intent']['import_kinds'], ['dialogue', 'image'])
        self.assertEqual(upgraded['inspection']['import_kinds'], ['dialogue', 'image'])
        self.assertEqual(path.read_bytes(), before)
        self.service._migrate_import_scopes()
        self.assertEqual(self.service._load(self.operation), upgraded)
