"""Disposable application integration for native intake, recovery and quotas."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from werkzeug.datastructures import FileStorage
import test_plugin_app as fixture
from test_game_asset_workspace import ArchiveCodec, ImageCodec, TextCodec, archive, png
from scriptneko.sdk import CodecRef, GameAssetRule, GameProfile, GameSource
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.graphic_limits import validate_inventory as validate_graphics
from scriptneko.services.attachment_limits import validate_inventory as validate_attachments


class NativeImportTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.service = self.runtime.game_asset_projects
        self.runtime.game_assets.register_archive_codec(ArchiveCodec())
        self.runtime.game_assets.register_image_codec(ImageCodec())
        self.runtime.templates.registry.register(TextCodec())
        self.text = b'[{"speaker":"Setsuna","text":"Hello","command":7}]'
        self.inputs = {'scene.int': archive({'script.cst': self.text, 'unknown.bin': b'keep'}),
                       'image.int': archive({'hero.hg3': png('red'), 'unknown.bin': b'keep'})}
        self.profile = GameProfile('fixture:game', '1.0.0', 'Fixture game', 'Fixture engine', 'Edition', (
            GameSource('scene.int', CodecRef('fixture:archive', '1.0.0'), (
                GameAssetRule('*.cst', 'dialogue', CodecRef('fixture:text', '1.0.0')),), sha256(self.inputs['scene.int']).hexdigest()),
            GameSource('image.int', CodecRef('fixture:archive', '1.0.0'), (
                GameAssetRule('*.hg3', 'image', CodecRef('fixture:image', '1.0.0')),), sha256(self.inputs['image.int']).hexdigest())))
        self.runtime.game_assets.register_game_profile(self.profile)
        self.operation = uuid4().hex
        self.values = dict(name='Native fixture', folder='Native-' + self.operation[:12],
                           profile_id=self.profile.profile_id, profile_version='1.0.0', operation_id=self.operation,
                           source_locale='en', target_locale='pl')

    def post(self, inputs=None, values=None, client=None):
        inputs = self.inputs if inputs is None else inputs
        client = client or self.client
        values = values or self.values
        response = client.post('/api/v1/game-assets/imports', json=values | {
            'files': [{'name': name, 'size': len(raw)} for name, raw in inputs.items()]})
        if response.status_code not in (200, 202):
            return response
        identity = values['operation_id']
        for name, raw in inputs.items():
            for position in range(0, len(raw), 8 * 1024**2):
                chunk = raw[position:position + 8 * 1024**2]
                response = client.put('/api/v1/game-assets/imports/' + identity + '/sources/' + name + '/parts/' + str(position),
                    data=chunk, content_type='application/octet-stream', headers={'X-Part-SHA256': sha256(chunk).hexdigest()})
                if response.status_code != 200:
                    return response
        return client.post('/api/v1/game-assets/imports/' + identity + '/seal', json={})

    def ready(self, timeout=15):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = self.service.status(1, self.operation)
            if value['state'] in ('ready', 'failed'):
                self.assertEqual(value['state'], 'ready', value)
                return value
            time.sleep(.02)
        self.fail('Native import did not finish')

    def test_authorized_intake_publishes_normal_recipes_document_identity_and_graphics(self):
        response = self.post()
        self.assertEqual(response.status_code, 202, response.json)
        result = self.ready()
        self.assertEqual((result['inspection']['dialogue'], result['inspection']['image']), (1, 1))
        project = self.runtime.projects.get(1, result['project']['id'])
        self.assertEqual(project['templates'], result['templates'])
        self.assertEqual(len(result['files']), 1)
        recipe = self.runtime.transfers.selected_recipe(project['id'], result['files'][0])
        self.assertIn(recipe, result['templates'])
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM documents WHERE project_id=?', (project['id'],)).fetchone()[0], 1)
            self.assertEqual(work.connection.execute('SELECT count(*) FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id WHERE d.project_id=?', (project['id'],)).fetchone()[0], 0)
        self.assertEqual(self.runtime.project_graphics.page(Actor(1), project['id'])['total'], 1)

    def test_live_document_cache_reuses_only_an_admitted_snapshot(self):
        registry = self.runtime.templates.registry
        for maximum, calls in ((1024**2, 1), (64, 2), (0, 2)):
            self.operation = uuid4().hex
            self.values.update(operation_id=self.operation, folder='Native-' + self.operation[:12])
            with self.subTest(maximum=maximum), patch('scriptneko.adapters.game_asset_projects._document_budget',
                    return_value=maximum), patch.object(registry, '_parse', wraps=registry._parse) as parser:
                self.assertEqual(self.post().status_code, 202)
                result = self.ready()
                self.assertEqual(parser.call_count, calls)
                with self.runtime.project_work() as work:
                    row = work.connection.execute(
                        'SELECT snapshot FROM document_baselines JOIN documents ON documents.id=document_id WHERE project_id=?',
                        (result['project']['id'],)).fetchone()
                    snapshot = json.loads(row[0])
                    self.assertEqual(snapshot['units'][0]['speaker'], 'Setsuna')
                    self.assertEqual(snapshot['units'][0]['source'], 'Hello')
                    self.assertIn(snapshot['recipe_name'], result['templates'])

    def test_replay_compares_actual_archive_bytes_without_duplicate_projects_or_graphics(self):
        self.assertEqual(self.post().status_code, 202)
        first = self.ready()
        replay = self.post()
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json['project']['id'], first['project']['id'])
        changed = dict(self.inputs) | {'scene.int': archive({'script.cst': self.text.replace(b'Hello', b'Bye')})}
        rejected = self.post(changed)
        self.assertEqual(rejected.status_code, 409, rejected.json)
        self.assertEqual(rejected.json['code'], 'conflict')
        self.assertEqual(self.runtime.project_graphics.page(Actor(1), first['project']['id'])['total'], 1)

    def test_native_language_pair_reaches_project_and_source_graphics_and_is_frozen_for_replay(self):
        self.values.update(source_locale='ja', target_locale='de')
        self.assertEqual(self.post().status_code, 202)
        first = self.ready()
        project_id = first['project']['id']
        project = self.runtime.projects.get(1, project_id)
        self.assertEqual((project['source_locale'], project['target_locale']), ('ja', 'de'))
        self.assertEqual((first['source_locale'], first['target_locale']), ('ja', 'de'))
        stored = self.service._load(self.operation)
        self.assertEqual((stored['intent']['source_locale'], stored['intent']['target_locale']), ('ja', 'de'))
        graphics = self.runtime.project_graphics.page(Actor(1), project_id)
        self.assertEqual(graphics['locale'], 'de')
        self.assertEqual(graphics['total'], 1)
        self.assertEqual(graphics['graphics'][0]['source']['locale'], 'ja')
        replay = self.post()
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json['project']['id'], project_id)
        for change in ({'source_locale': 'en'}, {'target_locale': 'pl'}):
            response = self.post(values=self.values | change)
            self.assertEqual(response.status_code, 409, response.json)
            self.assertEqual(response.json['code'], 'conflict')
        self.assertEqual(self.runtime.project_graphics.page(Actor(1), project_id)['total'], 1)
        unchanged = self.runtime.projects.get(1, project_id)
        self.assertEqual((unchanged['source_locale'], unchanged['target_locale']), ('ja', 'de'))

    def test_native_import_requires_canonical_language_pair_before_creating_an_upload_job(self):
        files = [{'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]
        invalid = []
        for field in ('source_locale', 'target_locale'):
            missing = self.values | {'files': files}
            missing.pop(field)
            invalid.append(missing)
            for value in (None, '', '../en', 'en_US', 'JA', 'de-de', ['en']):
                invalid.append(self.values | {'files': files, field: value})
        with self.runtime.project_work() as work:
            before = work.connection.execute('SELECT count(*) FROM projects').fetchone()[0]
        for values in invalid:
            with self.subTest(locales=(values.get('source_locale'), values.get('target_locale'))):
                response = self.client.post('/api/v1/game-assets/imports', json=values)
                self.assertEqual(response.status_code, 400, response.json)
                self.assertFalse(self.service._directory(self.operation).exists())
        self.assertEqual(list(self.service.root.iterdir()), [])
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute('SELECT count(*) FROM projects').fetchone()[0], before)

    def test_import_receipt_without_frozen_language_pair_requires_a_new_operation(self):
        values = self.values | {'files': [{'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]}
        self.assertEqual(self.client.post('/api/v1/game-assets/imports', json=values).status_code, 202)
        job = self.service._load(self.operation)
        job['intent'].pop('source_locale')
        self.service._save(job)
        response = self.client.get('/api/v1/game-assets/imports/' + self.operation)
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(response.json['code'], 'lineage')
        self.assertIsNone(self.service._load(self.operation)['project'])

    def test_profile_catalog_marks_missing_document_codec_unavailable_without_500(self):
        source = GameSource('other.int', CodecRef('fixture:archive', '1.0.0'), (
            GameAssetRule('*.cst', 'dialogue', CodecRef('missing:text', '1.0.0')),))
        self.runtime.game_assets.register_game_profile(GameProfile('fixture:missing', '1.0.0', 'Missing', 'Engine', 'Edition', (source,)))
        response = self.client.get('/api/v1/game-assets/profiles')
        self.assertEqual(response.status_code, 200, response.json)
        item = next(i for i in response.json['items'] if i['profile_id'] == 'fixture:missing')
        self.assertEqual(item['availability']['read'], False)

    def test_shared_codec_keeps_distinct_extension_recipes_through_replay_native_export_and_zip(self):
        originals = {'first.a': self.text, 'second.b': self.text.replace(b'Hello', b'Goodbye')}
        raw = archive(originals)
        profile = GameProfile('fixture:multi-extension', '1.0.0', 'Two extensions', 'Engine', 'Edition', (
            GameSource('scene.int', CodecRef('fixture:archive', '1.0.0'), (
                GameAssetRule('*.a', 'dialogue', CodecRef('fixture:text', '1.0.0')),
                GameAssetRule('*.b', 'dialogue', CodecRef('fixture:text', '1.0.0'))), sha256(raw).hexdigest()),))
        self.runtime.game_assets.register_game_profile(profile)
        self.values['profile_id'] = profile.profile_id
        self.assertEqual(self.post({'scene.int': raw}).status_code, 202)
        result = self.ready()
        project_id = result['project']['id']
        files = result['files']
        recipes = {path: self.runtime.transfers.selected_recipe(project_id, path) for path in files}
        self.assertEqual(len(files), 2)
        self.assertEqual(len(set(recipes.values())), 2)
        for path, recipe_name in recipes.items():
            self.assertEqual(self.runtime.templates.get_template(recipe_name).file_extension, Path(path).suffix)
        self.assertEqual(set(recipes.values()), set(result['templates']))
        inventory = self.runtime.file_catalog.list(Actor(1), project_id)['files']
        self.assertEqual({item['file_key'] for item in inventory}, set(files))
        self.assertTrue(all(not item['missing'] for item in inventory))
        with self.runtime.project_work() as work:
            record = work.projects.get(project_id)
        self.assertEqual(set(self.runtime.file_catalog.scan(record)), set(files))
        replay = self.post({'scene.int': raw})
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json['templates'], result['templates'])

        def wait(read, expected):
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                value = read()
                state = value.get('status', value.get('state'))
                if state == expected:
                    return value
                if state in ('failed', 'cancelled'):
                    self.fail(str(value))
                time.sleep(.02)
            self.fail('Native extension fixture operation did not finish')

        native_id = uuid4().hex
        self.runtime.game_asset_exports.prepare(1, project_id, native_id, include_images=True)
        wait(lambda: self.runtime.game_asset_exports.status(1, native_id), 'ready')
        exported = self.runtime.game_asset_exports.file(1, project_id, native_id, 'scene.int')[0]
        self.assertEqual(exported.read_bytes(), raw)

        packages = self.runtime.project_packages
        zip_id = uuid4().hex
        packages.export(1, project_id, {'operation_id': zip_id})
        wait(lambda: packages.get(1, zip_id), 'completed')
        packaged = packages.content(1, zip_id)[0].read_bytes()
        restore_id = uuid4().hex
        packages.upload(1, {'operation_id': restore_id, 'filename': 'multi-extension.zip', 'size': len(packaged)})
        for offset in range(0, len(packaged), 8 * 1024**2):
            part = packaged[offset:offset + 8 * 1024**2]
            packages.part(1, restore_id, offset, part, sha256(part).hexdigest())
        packages.validate(1, restore_id)
        wait(lambda: packages.get(1, restore_id), 'preview')
        packages.apply(1, restore_id, {})
        restored = wait(lambda: packages.get(1, restore_id), 'completed')['result']['project_id']
        restored_files = self.runtime.file_catalog.list(Actor(1), restored)['files']
        self.assertEqual({item['file_key'] for item in restored_files}, set(files))
        self.assertTrue(all(not item['missing'] for item in restored_files))
        self.assertEqual({path: self.runtime.transfers.selected_recipe(restored, path) for path in files}, recipes)
        restored_export = uuid4().hex
        self.runtime.game_asset_exports.prepare(1, restored, restored_export, include_images=True)
        wait(lambda: self.runtime.game_asset_exports.status(1, restored_export), 'ready')
        self.assertEqual(self.runtime.game_asset_exports.file(1, restored, restored_export, 'scene.int')[0].read_bytes(), raw)

    def test_guest_and_member_authorization_precedes_multipart_parsing(self):
        class NoRead(BytesIO):
            def read(self, *args):
                raise AssertionError('Unauthorized body was read')
            def readinto(self, *args):
                raise AssertionError('Unauthorized body was read')
        for authenticated, status in ((False, 401), (True, 403)):
            client = self.runtime.app.test_client()
            if authenticated:
                fixture.authenticate(client, admin=False)
            response = client.open('/api/v1/game-assets/imports', method='POST',
                                   input_stream=NoRead(b'invalid multipart'),
                                   content_type='multipart/form-data; boundary=fixture', content_length=17)
            self.assertEqual(response.status_code, status, response.json)
        self.assertEqual(list(self.service.root.iterdir()), [])

    def test_metadata_validation_happens_before_reading_or_storing_native_upload(self):
        class NoRead(BytesIO):
            def read(self, *args):
                raise AssertionError('Invalid project metadata consumed upload')
        for change in ({'name': ''}, {'folder': '../escape'}):
            with self.assertRaises(ValueError):
                self.service.upload(1, self.values | change, [FileStorage(NoRead(b'x'), filename='scene.int')])
        self.assertEqual(list(self.service.root.iterdir()), [])

    def test_restart_after_inputs_received_recovers_exact_project_ownership(self):
        self.assertEqual(self.post().status_code, 202)
        ready = self.ready()
        job = self.service._load(self.operation)
        job.update(state='receiving', project=None)
        self.service._save(job)
        self.service.status(1, self.operation)
        recovered = self.ready()
        self.assertEqual(recovered['project']['id'], ready['project']['id'])
        self.assertEqual(self.runtime.project_graphics.page(Actor(1), ready['project']['id'])['total'], 1)

    def test_resume_publication_checks_pinned_codecs_and_frozen_profile_without_redecoding(self):
        self.assertEqual(self.post().status_code, 202)
        ready = self.ready()
        adapter = self.runtime.templates.registry.get('fixture:text')
        registered_image = self.runtime.game_assets._images['fixture:image']
        for mutation, code in (('document_version', 'version'), ('missing_image', 'unknown_codec'),
                               ('changed_profile', 'version')):
            job = self.service._load(self.operation)
            job.update(state='preparing', error=None)
            self.service._save(job)
            if mutation == 'document_version':
                adapter.version = '2.0.0'
            elif mutation == 'missing_image':
                del self.runtime.game_assets._images['fixture:image']
            else:
                from dataclasses import replace
                self.runtime.game_assets._profiles[self.profile.profile_id] = replace(self.profile, description='Changed frozen profile')
            with self.subTest(mutation=mutation), patch('scriptneko.adapters.game_asset_projects.create_workspace',
                    side_effect=AssertionError('A resumed publication must not decode archives')):
                self.service._run_import(self.operation)
                failed = self.service.status(1, self.operation)
                self.assertEqual(failed['state'], 'failed', failed)
                self.assertEqual(failed['error']['code'], code, failed)
            adapter.version = '1.0.0'
            self.runtime.game_assets._images['fixture:image'] = registered_image
            self.runtime.game_assets._profiles[self.profile.profile_id] = self.profile
        job = self.service._load(self.operation)
        job.update(state='preparing', error=None)
        self.service._save(job)
        with patch('scriptneko.adapters.game_asset_projects.create_workspace', side_effect=AssertionError('Unexpected decode')):
            self.service._run_import(self.operation)
        recovered = self.service.status(1, self.operation)
        self.assertEqual(recovered['state'], 'ready', recovered)
        self.assertEqual(recovered['project']['id'], ready['project']['id'])
        self.assertEqual(self.runtime.project_graphics.page(Actor(1), ready['project']['id'])['total'], 1)

    def test_interrupted_missing_upload_unlocks_same_operation_for_verified_reupload(self):
        self.assertEqual(self.post().status_code, 202)
        ready = self.ready()
        job = self.service._load(self.operation)
        job.update(state='receiving', project=None)
        self.service._save(job)
        (self.service._directory(self.operation) / 'inputs' / 'scene.int').unlink()
        deadline = time.monotonic() + 15
        failed = self.service.status(1, self.operation)
        while failed['state'] == 'receiving' and time.monotonic() < deadline:
            time.sleep(.02)
            failed = self.service.status(1, self.operation)
        self.assertEqual(failed['state'], 'failed')
        self.assertTrue(failed['requires_upload'])
        replay = self.post()
        self.assertEqual(replay.status_code, 202, replay.json)
        recovered = self.ready()
        self.assertEqual(recovered['project']['id'], ready['project']['id'])

    def test_graphics_only_native_scope_can_save_configuration_and_finalize_without_recipes(self):
        response = self.post({'image.int': self.inputs['image.int']})
        self.assertEqual(response.status_code, 202, response.json)
        ready = self.ready()
        project = ready['project']['id']
        self.assertEqual(ready['templates'], [])
        self.assertTrue(self.service.graphics_only_ready(1, project))
        before = self.runtime.project_configuration.read(1, project)
        state = before
        saved = self.runtime.project_configuration.update(1, project, {'revision': state['revision'], 'templates': []})
        self.assertEqual(saved['templates'], [])
        finalized = self.runtime.project_imports.finalize(1, project, [])
        self.assertEqual(finalized['status'], 'active')
        with self.assertRaises(ValueError):
            self.runtime.project_imports.finalize(1, fixture.project_id(), [])

    def test_unexpected_worker_failure_is_redacted_in_public_progress(self):
        with patch('scriptneko.adapters.game_asset_projects.create_workspace', side_effect=RuntimeError('PRIVATE_API_KEY C:/private')):
            self.assertEqual(self.post().status_code, 202)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                value = self.service.status(1, self.operation)
                if value['state'] == 'failed':
                    break
                time.sleep(.02)
        self.assertEqual(value['state'], 'failed')
        self.assertNotIn('PRIVATE_API_KEY', json.dumps(value))
        self.assertNotIn('C:/private', json.dumps(value))


    def test_loose_sources_above_256_survive_resume_native_export_and_project_zip(self):
        from scriptneko.sdk import SingleFileArchiveCodec
        codec = SingleFileArchiveCodec('fixture:loose')
        self.runtime.game_assets.register_archive_codec(codec)
        self.inputs = {f'data/{index:03d}/story.cst': self.text for index in range(257)}
        self.profile = GameProfile('fixture:many', '1.0.0', 'Many files', 'Loose engine', 'Edition', tuple(
            GameSource(name, CodecRef(codec.codec_id, codec.version, {'member_name': 'story.cst'}), (
                GameAssetRule('*.cst', 'dialogue', CodecRef('fixture:text', '1.0.0')),), sha256(raw).hexdigest())
            for name, raw in self.inputs.items()))
        self.runtime.game_assets.register_game_profile(self.profile)
        self.values.update(profile_id=self.profile.profile_id)
        declarations = self.values | {'files': [{'name': name, 'size': len(raw)} for name, raw in self.inputs.items()]}
        self.assertEqual(self.client.post('/api/v1/game-assets/imports', json=declarations).status_code, 202)
        name, raw = next(iter(self.inputs.items()))
        url = '/api/v1/game-assets/imports/' + self.operation + '/sources/' + name + '/parts/0'
        self.assertEqual(self.client.put(url, data=raw, content_type='application/octet-stream',
                                        headers={'X-Part-SHA256': sha256(raw).hexdigest()}).status_code, 200)
        resumed = self.client.post('/api/v1/game-assets/imports', json=declarations)
        self.assertIn(resumed.status_code, (200, 202))
        self.assertEqual(len(resumed.json['upload']['sources']), 257)
        self.assertEqual(resumed.json['upload']['received_bytes'], len(raw))
        self.assertEqual(self.post().status_code, 202)
        project = self.ready(timeout=90)['project']['id']

        def wait(read, expected):
            # This exercises hundreds of physical files, not an export SLA.
            # Windows filesystem checks may run alongside native codec QA.
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                value = read()
                if value.get('status', value.get('state')) == expected:
                    return value
                if value.get('status', value.get('state')) in ('failed', 'cancelled'):
                    self.fail(str(value))
                time.sleep(.02)
            self.fail('Many-source native flow did not finish: ' + str({
                key: value.get(key) for key in ('state', 'status', 'progress', 'error')}))

        def native_export(project_id):
            operation = uuid4().hex
            self.runtime.game_asset_exports.prepare(1, project_id, operation, include_images=True)
            result = wait(lambda: self.runtime.game_asset_exports.status(1, operation), 'ready')
            self.assertEqual(len(result['outputs']), len(self.inputs))
            for name, raw in self.inputs.items():
                self.assertEqual(self.runtime.game_asset_exports.file(1, project_id, operation, name)[0].read_bytes(), raw)
        native_export(project)
        packages = self.runtime.project_packages
        export_id = uuid4().hex
        packages.export(1, project, {'operation_id': export_id})
        wait(lambda: packages.get(1, export_id), 'completed')
        content = packages.content(1, export_id)[0].read_bytes()
        restore_id = uuid4().hex
        packages.upload(1, {'operation_id': restore_id, 'filename': 'many-files.zip', 'size': len(content)})
        for offset in range(0, len(content), 8 * 1024**2):
            part = content[offset:offset + 8 * 1024**2]
            packages.part(1, restore_id, offset, part, sha256(part).hexdigest())
        packages.validate(1, restore_id)
        wait(lambda: packages.get(1, restore_id), 'preview')
        packages.apply(1, restore_id, {})
        restored = wait(lambda: packages.get(1, restore_id), 'completed')['result']['project_id']
        native_export(restored)


class NativeCapacityTests(unittest.TestCase):
    def test_graphic_and_attachment_inventories_have_independent_appropriate_budgets(self):
        validate_graphics([1] * 26035)
        validate_attachments([(None, 8 * 1024**2)] * 64, graphics=[1] * 26035)
        for sizes in ([0], [32 * 1024**2 + 1], [1] * 100001, [32 * 1024**2] * 513):
            with self.subTest(length=len(sizes)), self.assertRaises(EditError):
                validate_graphics(sizes)
        with self.assertRaises(EditError):
            validate_attachments([(None, 8 * 1024**2)] * 65)

    def test_installation_graphic_quota_allows_native_libraries_above_four_gib(self):
        from scriptneko.adapters.persistence.project_graphics import ProjectGraphicsRepository
        from scriptneko.domain.project_graphics import MAX_GLOBAL_BYTES
        class Cursor:
            def __init__(self, row):
                self.row = row
            def fetchone(self):
                return self.row
        class Connection:
            def __init__(self, used):
                self.used, self.inserted = used, []
            def execute(self, statement, parameters=()):
                if 'count(*) FROM project_graphic_versions' in statement:
                    return Cursor((0,))
                if 'SELECT id FROM project_graphic_blobs' in statement:
                    return Cursor(None)
                if 'sum(size)' in statement:
                    return Cursor((self.used,))
                if 'max(number)' in statement:
                    return Cursor((1,))
                self.inserted.append(statement)
                return Cursor(None)
        prepared = dict(size=1, sha256='a' * 64, mime='image/png', width=1, height=1,
                        content=b'x', filename='image.png')
        self.assertEqual(MAX_GLOBAL_BYTES, 64 * 1024**3)
        connection = Connection(5 * 1024**3)
        result = ProjectGraphicsRepository(connection).add_version(1, 'p', 'g', 'source', 'en', None, prepared)
        self.assertEqual(len(result), 32)
        self.assertTrue(connection.inserted)
        with self.assertRaises(EditError):
            ProjectGraphicsRepository(Connection(MAX_GLOBAL_BYTES)).add_version(1, 'p', 'g', 'source', 'en', None, prepared)


if __name__ == '__main__':
    unittest.main()
