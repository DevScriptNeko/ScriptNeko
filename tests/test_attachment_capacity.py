"""Real receipts and SQLite concurrency; no live installation or large payloads."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from test_attachments import Scenarios
from test_collaboration_http import PNG
from scriptneko.adapters.persistence.migrations import migrate, MIGRATIONS
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.services.edits import Actor, EditError
from scriptneko.services import attachment_limits as limits


class CapacityScenarios:
    setUp = Scenarios.setUp
    upload = Scenarios.upload
    delete = Scenarios.delete
    rows = Scenarios.rows
    files = Scenarios.files

    def test_entry_quota_exact_sizes_replay_and_deleted_capacity(self):
        operation = uuid4().hex
        with patch.object(limits, 'MAX_ENTRY_FILES', 1):
            first = self.upload(operation)
            self.assertEqual(first.status_code, 200, first.json)
            self.assertEqual(self.upload(operation).json, first.json)
            self.assertEqual(self.upload().status_code, 413)
            with self.service.work() as work:
                row = work.attachments.get(first.json['attachment_id'])
                self.assertEqual(row['size'], len(PNG))
            self.assertEqual(len(self.files()), 1)
            self.assertEqual(self.delete(first.json['attachment_id']).status_code, 200)
            self.assertEqual(self.upload().status_code, 200)

    def test_failed_publication_reserves_project_capacity_and_retry_consumes_it_once(self):
        operation = uuid4().hex
        with patch.object(limits, 'MAX_PROJECT_BYTES', len(PNG)):
            with patch.object(self.service.images, 'publish', side_effect=EditError('unavailable', 'Synthetic failure')):
                self.assertEqual(self.upload(operation).status_code, 503)
            self.assertEqual(self.rows(), [])
            self.assertEqual(self.upload().status_code, 413)
            with self.service.work() as work:
                self.assertEqual(limits.usage(work.connection, self.project), (1, len(PNG)))
            self.assertEqual(self.upload(operation).status_code, 200)
            with self.service.work() as work:
                self.assertEqual(limits.usage(work.connection, self.project), (1, len(PNG)))

    def test_cleanup_failure_does_not_free_space_before_file_is_deleted(self):
        with patch.object(limits, 'MAX_PROJECT_BYTES', len(PNG)):
            first = self.upload().json['attachment_id']
            with patch.object(self.service.images, 'remove', side_effect=OSError('Synthetic failure')):
                self.assertEqual(self.delete(first).status_code, 200)
            self.assertEqual(self.upload().status_code, 413)
            with self.service.work() as work:
                self.assertEqual(limits.usage(work.connection, self.project), (1, len(PNG)))
            self.now += 31
            self.service.tick()
            self.assertEqual(self.upload().status_code, 200)

    def test_concurrent_different_entries_cannot_oversubscribe_project(self):
        def upload(entry):
            try:
                return self.service.upload(Actor(2), self.project, entry, uuid4().hex, BytesIO(PNG), 'x.png')
            except EditError as error:
                return error.code
        with patch.object(limits, 'MAX_PROJECT_FILES', 1), ThreadPoolExecutor(2) as pool:
            results = list(pool.map(upload, (self.entry, self.other)))
        self.assertEqual(sum(isinstance(row, dict) for row in results), 1)
        self.assertEqual(results.count('too_large'), 1)
        with self.service.work() as work:
            self.assertEqual(limits.usage(work.connection, self.project), (1, len(PNG)))

    def test_task_and_entry_attachments_share_project_capacity(self):
        from test_task_attachments_v3 import Scenarios as TaskAttachments
        first = self.upload().json['attachment_id']
        task_response = self.admin.post('/api/v1/projects/' + self.project + '/tasks', json={
            'title': 'Synthetic task', 'command_version': 2, 'assigned_to': None,
            'entry_id': None, 'document_id': None, 'operation_id': uuid4().hex})
        self.assertEqual(task_response.status_code, 200, task_response.json)
        task = task_response.json['task_id']
        url = '/api/v1/projects/' + self.project + '/tasks/' + str(task) + '/attachments'
        with patch.object(limits, 'MAX_PROJECT_FILES', 1):
            self.assertEqual(TaskAttachments.upload(self, url, filename='x.txt', data=b'x').status_code, 413)
            self.assertEqual(self.delete(first).status_code, 200)
            self.assertEqual(TaskAttachments.upload(self, url, filename='x.txt', data=b'x').status_code, 200)
            self.assertEqual(self.upload().status_code, 413)

    def test_full_capacity_does_not_block_task_creation_without_files(self):
        self.assertEqual(self.upload().status_code, 200)
        with patch.object(limits, 'MAX_PROJECT_FILES', 0):
            response = self.admin.post('/api/v1/projects/' + self.project + '/tasks', json={
                'title': 'No new attachment bytes', 'command_version': 2, 'assigned_to': None,
                'entry_id': None, 'document_id': None, 'operation_id': uuid4().hex})
        self.assertEqual(response.status_code, 200, response.json)
        with self.service.work() as work:
            self.assertEqual(limits.usage(work.connection, self.project), (1, len(PNG)))

    def test_task_thumbnail_rechecks_access_after_decode(self):
        response = self.admin.post('/api/v1/projects/' + self.project + '/tasks', json={
            'title': 'Image authority', 'command_version': 2, 'assigned_to': None,
            'entry_id': None, 'document_id': None, 'operation_id': uuid4().hex})
        task = response.json['task_id']
        service = self.runtime.tasks
        attachment = service.upload_attachment(Actor(2), self.project, task, uuid4().hex, BytesIO(PNG), 'safe.png')
        original = service.media.thumbnail
        def revoke(data):
            result = original(data)
            self.runtime.projects.assign(1, self.project, 2, remove=True)
            return result
        with patch.object(service.media, 'thumbnail', revoke), self.assertRaises(EditError) as caught:
            service.read_attachment_image(Actor(2), self.project, task, attachment['attachment_id'], thumbnail=True)
        self.assertEqual(caught.exception.code, 'forbidden')

    def test_dialogue_thumbnail_rechecks_access_after_decode(self):
        response = self.upload()
        attachment = response.json['attachment_id']
        original = self.service.images.thumbnails
        def revoke(data, profile):
            result = original(data, profile)
            self.runtime.projects.assign(1, self.project, 2, remove=True)
            return result
        with patch.object(self.service.images, 'thumbnails', revoke), self.assertRaises(EditError) as caught:
            self.service.thumbnail(Actor(2), self.project, self.entry, attachment)
        self.assertEqual(caught.exception.code, 'forbidden')


class LocalCapacityTests(CapacityScenarios, fixture.AppTestCase):
    profile = 'local'


class TeamCapacityTests(CapacityScenarios, fixture.AppTestCase):
    profile = 'team'


class CapacityMigrationTests(TestCase):
    def test_upgrade_records_unknown_historical_size_without_opening_any_game_file(self):
        with TemporaryDirectory() as temporary:
            database = Path(temporary) / 'data.sqlite'
            migrate(database, migrations=MIGRATIONS[:-1])
            with connect(database) as conn:
                conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES ('p','P','p','{}')")
                conn.execute("INSERT INTO documents(id,project_id,file_key) VALUES ('d','p','a.json')")
                conn.execute("INSERT INTO translator_editor_entries(id,document_id,unit_id,source_text,unit_order) VALUES (1,'d','one','Hello',0)")
                conn.execute("INSERT INTO translator_editor_attachments(entry_id,document_id,filename) VALUES (1,'d','missing.png')")
                conn.commit()
            self.assertEqual(migrate(database), 1)
            with connect(database) as conn:
                self.assertIsNone(conn.execute('SELECT size FROM translator_editor_attachments').fetchone()[0])
                self.assertEqual(limits.usage(conn, 'p'), (1, limits.MAX_FILE_BYTES))
                with patch.object(limits, 'MAX_PROJECT_BYTES', limits.MAX_FILE_BYTES), self.assertRaises(EditError):
                    limits.require_capacity(conn, 'p', 1, 1)
                self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
