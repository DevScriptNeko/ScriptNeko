"""Native export snapshot, publication windows and project authorization."""
from hashlib import sha256
from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
import test_game_asset_imports as native_import_fixture
from test_game_asset_workspace import archive, png
from scriptneko.sdk import CodecRef, GameAssetError, GameAssetRule, GamePackage, GameProfile, GameSource, NativeFile
from scriptneko.services.edits import Actor, Edit


class NativeExportTests(fixture.AppTestCase):
    setUp = native_import_fixture.NativeImportTests.setUp
    post = native_import_fixture.NativeImportTests.post
    ready = native_import_fixture.NativeImportTests.ready

    def imported(self):
        self.assertEqual(self.post().status_code, 202)
        result = self.ready()
        self.project_id = result['project']['id']
        self.imported_result = result
        return result

    def wait_export(self, identity, expected='ready'):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            result = self.runtime.game_asset_exports.status(1, identity)
            if result['state'] in ('ready', 'failed'):
                self.assertEqual(result['state'], expected, result)
                return result
            time.sleep(.02)
        self.fail('Export did not reach a terminal state')

    def export(self, *, include_images=True):
        identity = uuid4().hex
        self.runtime.game_asset_exports.prepare(1, self.project_id, identity, include_images=include_images)
        return identity, self.wait_export(identity)

    def test_no_edit_export_is_byte_identical_and_download_is_admin_scoped(self):
        self.imported()
        identity, result = self.export()
        for output in result['outputs']:
            path, evidence = self.runtime.game_asset_exports.file(1, self.project_id, identity, output['name'])
            self.assertEqual(path.read_bytes(), self.inputs[output['name']])
            self.assertEqual(evidence['sha256'], sha256(path.read_bytes()).hexdigest())
        other = self.runtime.app.test_client()
        fixture.authenticate(other, admin=False)
        response = other.get(f'/api/v1/projects/{self.project_id}/game-assets/exports/{identity}/files/scene.int')
        self.assertEqual(response.status_code, 403)

    def translated_and_approved(self):
        result = self.imported()
        actor = Actor(1)
        source_key = result['files'][0]
        plan = self.runtime.document_imports.preview(actor, self.project_id, {'source_key': source_key})['plan']
        self.runtime.document_imports.apply(actor, self.project_id, plan['id'],
                                           {'choices': {c['key']: 'import' for c in plan['changes']}})
        with self.runtime.edit_work() as work:
            entry = work.connection.execute('SELECT e.* FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id WHERE d.project_id=?', (self.project_id,)).fetchone()
        self.runtime.edits.apply(actor, [Edit(self.project_id, entry['document_id'], entry['id'], entry['revision'], {'target_text': 'Cześć'})], uuid4().hex)
        graphic = self.runtime.project_graphics.page(actor, self.project_id)['graphics'][0]
        localized = self.runtime.project_graphics.upload_version(actor, self.project_id, graphic['id'], {
            'operation_id': uuid4().hex, 'expected_revision': graphic['revision'], 'kind': 'localized',
            'locale': 'pl', 'source_version_id': graphic['current_source_version_id']}, BytesIO(png('blue')), 'hero-pl.png')
        localized = self.runtime.project_graphics.review(actor, self.project_id, graphic['id'], localized['version']['id'], {
            'operation_id': uuid4().hex, 'expected_revision': localized['version']['review_revision'],
            'expected_source_version_id': localized['graphic']['current_source_version_id'], 'state': 'in_review', 'reason': ''})
        reviewed = self.runtime.project_graphics.review(actor, self.project_id, graphic['id'], localized['version']['id'], {
            'operation_id': uuid4().hex, 'expected_revision': localized['version']['review_revision'],
            'expected_source_version_id': localized['graphic']['current_source_version_id'], 'state': 'approved', 'reason': ''})
        return reviewed

    def test_translated_rows_and_approved_graphics_use_normal_modules(self):
        self.translated_and_approved()
        identity, exported = self.export()
        scene_path, _ = self.runtime.game_asset_exports.file(1, self.project_id, identity, 'scene.int')
        image_path, _ = self.runtime.game_asset_exports.file(1, self.project_id, identity, 'image.int')
        scene = {k: bytes.fromhex(v) for k, v in json.loads(scene_path.read_bytes()).items()}
        images = {k: bytes.fromhex(v) for k, v in json.loads(image_path.read_bytes()).items()}
        self.assertEqual(json.loads(scene['script.cst'])[0]['text'], 'Cześć')
        self.assertEqual(images['hero.hg3'], png('blue'))
        self.assertEqual(exported['selection']['translated_units'], 1)
        self.assertEqual(exported['selection']['localized_frames'], 1)

    def test_stale_native_adapter_version_rejects_export_before_delivery(self):
        self.imported()
        self.runtime.templates.registry.get('fixture:text').version = '2.0.0'
        identity = uuid4().hex
        self.runtime.game_asset_exports.prepare(1, self.project_id, identity, include_images=True)
        failed = self.wait_export(identity, 'failed')
        self.assertEqual(failed['error']['code'], 'version')
        self.assertFalse((self.service._directory(identity) / 'delivery').exists())

    def test_before_and_after_rename_crashes_recover_sealed_delivery_without_repacking(self):
        self.imported()
        exporter = self.runtime.game_asset_exports
        for when in ('before', 'after'):
            identity = uuid4().hex
            original = exporter._publish
            def fail(job, source_id, publication, snapshot, directory, outputs):
                if when == 'after':
                    (directory / 'staged-delivery').rename(directory / 'delivery')
                raise RuntimeError('Simulated process interruption')
            with patch.object(exporter, '_publish', side_effect=fail):
                exporter.prepare(1, self.project_id, identity, include_images=True)
                self.wait_export(identity, 'failed')
            job = self.service._load(identity)
            job.update(state='preparing', error=None)
            self.service._save(job)
            with patch('scriptneko.adapters.game_asset_exports.export_workspace', side_effect=AssertionError('Sealed export was repacked')):
                recovered = self.wait_export(identity)
            self.assertEqual(len(recovered['outputs']), 2)
            for output in recovered['outputs']:
                path, _ = exporter.file(1, self.project_id, identity, output['name'])
                self.assertEqual(path.read_bytes(), self.inputs[output['name']])

    def test_existing_delivery_without_evidence_or_with_unknown_files_is_never_adopted(self):
        self.imported()
        identity, _ = self.export()
        directory = self.service._directory(identity)
        (directory / 'delivery' / 'unexpected.bin').write_bytes(b'unknown')
        job = self.service._load(identity)
        job.update(state='preparing', error=None)
        self.service._save(job)
        failed = self.wait_export(identity, 'failed')
        self.assertEqual(failed['error']['code'], 'lineage')
        self.assertEqual((directory / 'delivery' / 'unexpected.bin').read_bytes(), b'unknown')
        (directory / 'delivery' / 'unexpected.bin').unlink()
        (directory / 'commit.json').unlink()
        job = self.service._load(identity)
        job.update(state='preparing', error=None)
        self.service._save(job)
        failed = self.wait_export(identity, 'failed')
        self.assertEqual(failed['error']['code'], 'lineage')

    def test_actor_revocation_during_writer_cancels_before_publication(self):
        self.imported()
        def revoked(workspace, destination, registry, formats, **kwargs):
            with self.runtime.project_work(write=True) as work:
                work.connection.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
                work.commit()
            # The guard deliberately throttles authorization checks to 0.5 s.
            # Advance only its clock at this cancellation checkpoint so the
            # revoked actor is checked even when this mock writer is immediate.
            with patch('scriptneko.adapters.game_asset_projects.monotonic', return_value=time.monotonic() + 1):
                kwargs['cancel']()
            raise AssertionError('Revoked actor continued native write')
        identity = uuid4().hex
        with patch('scriptneko.adapters.game_asset_exports.export_workspace', side_effect=revoked):
            self.runtime.game_asset_exports.prepare(1, self.project_id, identity, include_images=True)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                job = self.service._load(identity)
                if job['state'] == 'failed':
                    break
                time.sleep(.02)
        self.assertEqual(job['state'], 'failed')
        self.assertEqual(job['error']['code'], 'unauthenticated')
        self.assertFalse((self.service._directory(identity) / 'delivery').exists())

    def test_shutdown_cancellation_preserves_snapshot_and_defers_resume_until_runtime_restarts(self):
        self.imported()
        identity = uuid4().hex
        def interrupted(workspace, destination, registry, formats, **kwargs):
            self.runtime.closing.set()
            kwargs['cancel']()
            raise AssertionError('Native export ignored shutdown')
        try:
            with patch('scriptneko.adapters.game_asset_exports.export_workspace', side_effect=interrupted) as writer:
                self.runtime.game_asset_exports.prepare(1, self.project_id, identity, include_images=True)
                deadline = time.monotonic() + 15
                while identity in self.service.running and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertNotIn(identity, self.service.running)
                job = self.service._load(identity)
                self.assertEqual(job['state'], 'preparing')
                self.assertTrue((self.service._directory(identity) / 'snapshot.json').is_file())
                for _ in range(3):
                    self.assertEqual(self.runtime.game_asset_exports.status(1, identity)['state'], 'preparing')
                self.assertEqual(writer.call_count, 1)
                self.assertNotIn(identity, self.service.running)
            self.runtime.closing.clear()
            resumed = self.wait_export(identity)
            self.assertEqual(len(resumed['outputs']), 2)
        finally:
            self.runtime.closing.clear()

    def test_image_choice_is_required_strict_and_frozen_on_the_operation_id(self):
        self.imported()
        exporter = self.runtime.game_asset_exports
        for invalid in (None, 0, 1, 'false', [], {}):
            identity = uuid4().hex
            with self.subTest(invalid=invalid), self.assertRaises(GameAssetError) as error:
                exporter.prepare(1, self.project_id, identity, include_images=invalid)
            self.assertEqual(error.exception.code, 'invalid')
            self.assertFalse(self.service._directory(identity).exists())
        with self.assertRaises(TypeError):
            exporter.prepare(1, self.project_id, uuid4().hex)
        identity = uuid4().hex
        initial = exporter.prepare(1, self.project_id, identity, include_images=False)
        self.assertEqual(initial['selection'], {'include_images': False})
        self.assertFalse(self.wait_export(identity)['selection']['include_images'])
        self.assertFalse(exporter.prepare(1, self.project_id, identity, include_images=False)['selection']['include_images'])
        with self.assertRaises(GameAssetError) as error:
            exporter.prepare(1, self.project_id, identity, include_images=True)
        self.assertEqual(error.exception.code, 'conflict')
        self.assertFalse(self.service._load(identity)['include_images'])

    def test_text_only_export_retains_original_images_and_the_complete_plan(self):
        self.translated_and_approved()
        before = self.runtime.game_asset_exports.application_plan(1, self.project_id)
        with patch.object(self.runtime.game_assets, 'encode', side_effect=AssertionError('Ignored images must not be encoded')):
            identity, receipt = self.export(include_images=False)
        scene, _ = self.runtime.game_asset_exports.file(1, self.project_id, identity, 'scene.int')
        image, _ = self.runtime.game_asset_exports.file(1, self.project_id, identity, 'image.int')
        rows = {key: bytes.fromhex(value) for key, value in json.loads(scene.read_bytes()).items()}
        self.assertEqual(json.loads(rows['script.cst'])[0]['text'], 'Cześć')
        self.assertEqual(image.read_bytes(), self.inputs['image.int'])
        self.assertEqual({item['name'] for item in receipt['outputs']}, set(self.inputs))
        self.assertEqual(receipt['selection'], {'include_images': False, 'translated_units': 1,
                                                'localized_frames': 0, 'original_frames': 1})
        snapshot = json.loads((self.service._directory(identity) / 'snapshot.json').read_text())
        self.assertFalse(snapshot['include_images'])
        self.assertEqual(snapshot['replacements']['images'], {})
        self.assertEqual(self.runtime.game_asset_exports.application_plan(1, self.project_id), before)

    def test_text_only_snapshot_never_reads_graphics_tables_or_approved_image_blobs(self):
        self.translated_and_approved()
        project_work = self.runtime.project_work
        denied = []
        @contextmanager
        def protected_work(*arguments, **options):
            with project_work(*arguments, **options) as work:
                def authorize(action, table, _column, _database, _trigger):
                    if action == sqlite3.SQLITE_READ and table.startswith('project_graphic'):
                        denied.append(table)
                        return sqlite3.SQLITE_DENY
                    return sqlite3.SQLITE_OK
                work.connection.set_authorizer(authorize)
                try:
                    yield work
                finally:
                    work.connection.set_authorizer(None)
        with patch.object(self.runtime, 'project_work', side_effect=protected_work):
            _, receipt = self.export(include_images=False)
        self.assertEqual(receipt['state'], 'ready')
        self.assertEqual(denied, [])

    def test_invalid_approved_png_does_not_break_text_only_export(self):
        reviewed = self.translated_and_approved()
        version = reviewed['version']
        invalid = b'This is not PNG data'
        with self.runtime.project_work(write=True) as work:
            # Inject a malformed historical approved version at the storage
            # boundary. Existing versions/blobs stay immutable; no validation
            # trigger is disabled to manufacture this deliberately corrupt data.
            stored_version = dict(work.connection.execute('SELECT * FROM project_graphic_versions WHERE id=?',
                                                           (version['id'],)).fetchone())
            stored_blob = dict(work.connection.execute('SELECT * FROM project_graphic_blobs WHERE id=?',
                                                        (stored_version['blob_id'],)).fetchone())
            bad_blob = stored_blob | {'id': uuid4().hex, 'content': invalid,
                                     'size': len(invalid), 'sha256': sha256(invalid).hexdigest()}
            bad_version = stored_version | {'id': uuid4().hex, 'blob_id': bad_blob['id'],
                                           'number': stored_version['number'] + 1,
                                           'size': bad_blob['size'], 'sha256': bad_blob['sha256']}
            for table, row in (('project_graphic_blobs', bad_blob), ('project_graphic_versions', bad_version)):
                work.connection.execute('INSERT INTO ' + table + '(' + ','.join(row) + ') VALUES ('
                                        + ','.join('?' for _ in row) + ')', tuple(row.values()))
            work.connection.execute('''UPDATE project_graphic_localizations SET approved_version_id=?,current_version_id=?
                WHERE project_id=? AND graphic_id=? AND locale='pl' ''',
                                    (bad_version['id'], bad_version['id'], self.project_id, reviewed['graphic']['id']))
            work.commit()
        identity, receipt = self.export(include_images=False)
        self.assertEqual(receipt['state'], 'ready')
        image, _ = self.runtime.game_asset_exports.file(1, self.project_id, identity, 'image.int')
        self.assertEqual(image.read_bytes(), self.inputs['image.int'])
        identity = uuid4().hex
        self.runtime.game_asset_exports.prepare(1, self.project_id, identity, include_images=True)
        self.assertEqual(self.wait_export(identity, 'failed')['error']['code'], 'image')

    def test_ignored_graphic_changes_do_not_invalidate_text_snapshot_but_included_ones_do(self):
        reviewed = self.translated_and_approved()
        exporter = self.runtime.game_asset_exports
        capture = exporter._capture
        def edit_graphic_after_capture(job, workspace, publication, directory):
            snapshot = capture(job, workspace, publication, directory)
            with self.runtime.project_work(write=True) as work:
                work.connection.execute('UPDATE project_graphics SET revision=revision+1 WHERE id=?',
                                        (reviewed['graphic']['id'],))
                work.commit()
            return snapshot
        with patch.object(exporter, '_capture', side_effect=edit_graphic_after_capture):
            _, receipt = self.export(include_images=False)
            self.assertEqual(receipt['state'], 'ready')
            identity = uuid4().hex
            exporter.prepare(1, self.project_id, identity, include_images=True)
            self.assertEqual(self.wait_export(identity, 'failed')['error']['code'], 'conflict')
        self.assertFalse((self.service._directory(identity) / 'delivery').exists())

    def test_text_revisions_still_invalidate_a_text_only_snapshot(self):
        self.translated_and_approved()
        exporter = self.runtime.game_asset_exports
        capture = exporter._capture
        def edit_text_after_capture(job, workspace, publication, directory):
            snapshot = capture(job, workspace, publication, directory)
            with self.runtime.project_work(write=True) as work:
                work.connection.execute('''UPDATE translator_editor_entries SET target_text='Changed',revision=revision+1
                    WHERE document_id IN (SELECT id FROM documents WHERE project_id=?)''', (self.project_id,))
                work.commit()
            return snapshot
        identity = uuid4().hex
        with patch.object(exporter, '_capture', side_effect=edit_text_after_capture):
            exporter.prepare(1, self.project_id, identity, include_images=False)
            self.assertEqual(self.wait_export(identity, 'failed')['error']['code'], 'conflict')
        self.assertFalse((self.service._directory(identity) / 'delivery').exists())

    def test_mixed_archive_keeps_original_image_members_when_images_are_not_selected(self):
        raw = archive({'script.cst': self.text, 'hero.hg3': png('red'), 'unknown.bin': b'keep'})
        self.inputs = {'mixed.int': raw}
        self.profile = GameProfile('fixture:mixed-export', '1.0.0', 'Mixed archive', 'Engine', 'Edition', (
            GameSource('mixed.int', CodecRef('fixture:archive', '1.0.0'), (
                GameAssetRule('*.cst', 'dialogue', CodecRef('fixture:text', '1.0.0')),
                GameAssetRule('*.hg3', 'image', CodecRef('fixture:image', '1.0.0'))), sha256(raw).hexdigest()),))
        self.runtime.game_assets.register_game_profile(self.profile)
        self.values['profile_id'] = self.profile.profile_id
        self.translated_and_approved()
        identity, receipt = self.export(include_images=False)
        output, _ = self.runtime.game_asset_exports.file(1, self.project_id, identity, 'mixed.int')
        members = {key: bytes.fromhex(value) for key, value in json.loads(output.read_bytes()).items()}
        self.assertEqual(json.loads(members['script.cst'])[0]['text'], 'Cześć')
        self.assertEqual(members['hero.hg3'], png('red'))
        self.assertEqual(members['unknown.bin'], b'keep')
        self.assertEqual(len(receipt['outputs']), 1)

    def test_multipart_package_retains_every_volume_and_unchanged_image_members(self):
        from test_game_asset_packages import Package
        original_image = png('red')
        members = {'script.cst': self.text, 'hero.hg3': original_image, 'opaque.bin': b'keep'}
        payload = b''.join(members.values())
        self.inputs = {'index.bin': json.dumps({name: len(value) for name, value in members.items()}).encode(),
                       'payload.bin': payload,
                       'manifest.json': json.dumps({'sha256': sha256(payload).hexdigest(), 'size': len(payload)}).encode()}
        self.runtime.game_assets.register_package_codec(Package())
        self.profile = GameProfile('fixture:multipart-export-images', '1.0.0', 'Multipart', 'Engine', 'Edition', (
            GamePackage('index.bin', CodecRef('fixture:package', '1.0.0'),
                tuple(NativeFile(name, sha256(value).hexdigest()) for name, value in self.inputs.items()), (
                    GameAssetRule('*.cst', 'dialogue', CodecRef('fixture:text', '1.0.0')),
                    GameAssetRule('*.hg3', 'image', CodecRef('fixture:image', '1.0.0')))),))
        self.runtime.game_assets.register_game_profile(self.profile)
        self.values['profile_id'] = self.profile.profile_id
        self.translated_and_approved()
        identity, receipt = self.export(include_images=False)
        self.assertEqual({item['name'] for item in receipt['outputs']}, set(self.inputs))
        outputs = {name: self.runtime.game_asset_exports.file(1, self.project_id, identity, name)[0].read_bytes()
                   for name in self.inputs}
        sizes, offset, rebuilt = json.loads(outputs['index.bin']), 0, {}
        for name, size in sizes.items():
            rebuilt[name] = outputs['payload.bin'][offset:offset + size]
            offset += size
        self.assertEqual(rebuilt['hero.hg3'], original_image)
        self.assertEqual(rebuilt['opaque.bin'], b'keep')
        self.assertEqual(json.loads(rebuilt['script.cst'])[0]['text'], 'Cześć')
        self.assertEqual(json.loads(outputs['manifest.json']),
                         {'sha256': sha256(outputs['payload.bin']).hexdigest(), 'size': len(outputs['payload.bin'])})

    def test_frozen_snapshot_cannot_change_its_image_choice(self):
        self.translated_and_approved()
        exporter = self.runtime.game_asset_exports
        capture = exporter._capture
        def corrupt_choice(job, workspace, publication, directory):
            snapshot = capture(job, workspace, publication, directory)
            snapshot['include_images'] = True
            (directory / 'snapshot.json').write_text(json.dumps(snapshot), encoding='utf-8')
            return snapshot
        identity = uuid4().hex
        with patch.object(exporter, '_capture', side_effect=corrupt_choice), \
                patch('scriptneko.adapters.game_asset_exports.export_workspace', side_effect=AssertionError('Invalid scope reached a codec')):
            exporter.prepare(1, self.project_id, identity, include_images=False)
            self.assertEqual(self.wait_export(identity, 'failed')['error']['code'], 'snapshot_changed')
        self.assertFalse((self.service._directory(identity) / 'delivery').exists())


if __name__ == '__main__':
    unittest.main()
