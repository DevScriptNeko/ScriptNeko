"""Editor visibility is separate from lossless native archive ownership."""
from hashlib import sha256
import json
import time
from uuid import uuid4

import test_plugin_app as fixture
from test_game_asset_workspace import ArchiveCodec, TextCodec, archive
from scriptneko.adapters.persistence.projects import DocumentsRepository
from scriptneko.sdk import CodecRef, GameAssetRule, GameProfile, GameSource


class NativeCatalogTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.admin = self.runtime.app.test_client()
        fixture.authenticate(self.admin)
        self.runtime.game_assets.register_archive_codec(ArchiveCodec())
        self.runtime.templates.registry.register(TextCodec())
        self.raw = archive({'story.cst': b'[{"speaker":"Setsuna","text":"Hello","command":7}]',
                            'commands.cst': b'[]', 'other.bin': b'untouched'})
        self.profile = GameProfile('fixture:catalog', '1.0.0', 'Native human title', 'Engine', 'Edition', (
            GameSource('scene.int', CodecRef('fixture:archive', '1.0.0'), (
                GameAssetRule('*.cst', 'dialogue', CodecRef('fixture:text', '1.0.0')),), sha256(self.raw).hexdigest()),))
        self.runtime.game_assets.register_game_profile(self.profile)

    def create(self):
        operation = uuid4().hex
        response = self.admin.post('/api/v1/game-assets/imports', json={
            'name': 'Native human title', 'folder': 'native-' + operation,
            'profile_id': self.profile.profile_id, 'profile_version': '1.0.0', 'source_locale': 'en', 'target_locale': 'pl',
            'operation_id': operation, 'files': [{'name': 'scene.int', 'size': len(self.raw)}]})
        self.assertEqual(response.status_code, 202, response.json)
        response = self.admin.put('/api/v1/game-assets/imports/' + operation + '/sources/scene.int/parts/0',
                                  data=self.raw, content_type='application/octet-stream',
                                  headers={'X-Part-SHA256': sha256(self.raw).hexdigest()})
        self.assertEqual(response.status_code, 200, response.json)
        response = self.admin.post('/api/v1/game-assets/imports/' + operation + '/seal', json={})
        self.assertEqual(response.status_code, 202, response.json)
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            receipt = self.runtime.game_asset_projects.status(1, operation)
            if receipt['state'] in ('ready', 'failed'):
                self.assertEqual(receipt['state'], 'ready', receipt)
                return receipt
            time.sleep(.02)
        self.fail('Native catalog import did not finish')

    def test_only_original_command_only_scenarios_are_hidden_for_admin_and_members(self):
        receipt = self.create()
        project = receipt['project']['id']
        self.runtime.projects.assign(1, project, 2)
        paths = self.runtime.paths.projects / receipt['project']['folder']
        commands = next(paths.rglob('commands.cst'))
        story = next(paths.rglob('story.cst'))
        self.assertEqual(commands.read_bytes(), b'[]')
        self.assertEqual(receipt['files'], [story.relative_to(paths).as_posix()])
        with self.runtime.project_work(write=True) as work:
            original = work.connection.execute('''SELECT d.file_key,b.snapshot FROM documents d
                JOIN document_baselines b ON b.document_id=d.id WHERE d.project_id=?''', (project,)).fetchall()
            self.assertEqual(len(original), 2)
            baseline = next(row for row in original if row['file_key'].endswith('commands.cst'))
            self.assertEqual(json.loads(baseline['snapshot'])['units'], [])
            # A file deliberately imported later remains visible even if empty.
            (paths / 'manual-empty.cst').write_bytes(b'[]')
            DocumentsRepository(work.connection).ensure(project, 'manual-empty.cst')
            work.commit()
        member = self.runtime.app.test_client()
        fixture.authenticate(member, admin=False)
        for client in (self.admin, member):
            response = client.get(f'/api/v1/projects/{project}/files')
            self.assertEqual(response.status_code, 200, response.json)
            items = {row['file_key']: row for row in response.json['files']}
            self.assertEqual(set(items), {'manual-empty.cst', story.relative_to(paths).as_posix()})
            self.assertFalse(items['manual-empty.cst']['missing'])
        self.assertEqual(commands.read_bytes(), b'[]')
        with self.runtime.queue_starts.work() as work:
            model = work.jobs.metadata(project)
        self.assertEqual(set(self.runtime.queue_starts.sources.scan(model)),
                         {'manual-empty.cst', story.relative_to(paths).as_posix()})

    def test_project_display_uses_human_name_without_changing_native_storage_paths(self):
        receipt = self.create()
        page = self.admin.get('/editor/' + receipt['project']['folder'] + '/?project_id=' + receipt['project']['id'])
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn('<title>Native human title — ScriptNeko V3</title>', html)
        self.assertIn('>Native human title</strong>', html)
        self.assertIn(receipt['project']['folder'], html)

    def test_foreign_or_incomplete_publication_never_silently_hides_project_files(self):
        receipt = self.create()
        project = receipt['project']['id']
        publication = self.runtime.game_asset_projects._directory(receipt['import_id']) / 'publication.json'
        original = publication.read_bytes()
        publication.write_text('{"documents":{}}', encoding='utf-8')
        response = self.admin.get(f'/api/v1/projects/{project}/files')
        self.assertEqual(response.status_code, 503, response.json)
        self.assertNotIn(str(publication), response.get_data(as_text=True))
        publication.write_bytes(original)
        job = self.runtime.game_asset_projects._load(receipt['import_id'])
        job['project']['id'] = uuid4().hex
        self.runtime.game_asset_projects._save(job)
        self.assertEqual(self.admin.get(f'/api/v1/projects/{project}/files').status_code, 503)
