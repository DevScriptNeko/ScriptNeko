"""Root-post ZIP bytes, current authority, streaming bounds and spool ownership."""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import SpooledTemporaryFile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.adapters.task_attachment_archives import TaskAttachmentArchive
from scriptneko.services.edits import EditError


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create

    def resource(self):
        saved = self.create()
        self.assertEqual(saved.status_code, 200, saved.json)
        task_id = saved.json['task_id']
        base = f'{self.base}/{task_id}'
        return task_id, base + '/attachments', base + '/attachments/archive'

    def upload(self, url, name, content, *, comment_id=None):
        data = {'operation_id': uuid4().hex, 'file': (BytesIO(content), name)}
        if comment_id is not None:
            data['comment_id'] = str(comment_id)
        response = self.member.post(url, data=data, content_type='multipart/form-data')
        try:
            self.assertEqual(response.status_code, 200, response.json)
            return response.json['attachment_id']
        finally:
            # Werkzeug owns an additional encoded multipart fixture stream.
            response.request.environ['wsgi.input'].close()
            response.close()

    def test_root_files_only_binary_duplicates_headers_and_deterministic_bytes(self):
        task_id, files, url = self.resource()
        binary = bytes(range(256)) * 1024
        originals = [('Notes.txt', b'first'), ('notes.TXT', b'second'),
                     ('Notes (2).txt', b'third'), ('Załącznik.bin', binary)]
        for name, content in originals:
            self.upload(files, name, content)
        reply = self.member.post(f'{self.base}/{task_id}/comments', json={
            'text': 'Reply files stay with their reply', 'operation_id': uuid4().hex})
        self.assertEqual(reply.status_code, 200, reply.json)
        self.upload(files, 'Only-in-reply.txt', b'excluded', comment_id=reply.json['comment_id'])
        # The archive uses incremental BLOBs, never the full-file byte projection.
        with patch.object(TasksRepository, 'attachment', side_effect=AssertionError('Whole BLOB read')):
            response = self.member.get(url)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.mimetype, 'application/zip')
        self.assertIn(f'task_{task_id}_attachments.zip', response.headers['Content-Disposition'])
        self.assertTrue(response.headers['Content-Disposition'].startswith('attachment;'))
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(response.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response.headers['Content-Security-Policy'], 'sandbox')
        self.assertEqual(response.content_length, len(response.data))
        schema = json.loads((Path(__file__).resolve().parents[1] / 'schemas/tasks.openapi.json').read_text(encoding='utf-8'))
        route = '/api/v1/projects/{project_id}/tasks/{task_id}/attachments/archive'
        operation = schema['paths'][route]['get']
        self.assertEqual(operation['responses']['200']['content']['application/zip']['schema']['format'], 'binary')
        self.assertTrue({'400', '401', '403', '404', '409', '413', '503'} <= operation['responses'].keys())
        registered = {rule.rule for rule in self.app.url_map.iter_rules() if 'GET' in rule.methods}
        self.assertIn('/api/v1/projects/<project_id>/tasks/<int:task_id>/attachments/archive', registered)
        invalid = self.member.get(url + '?unknown=1')
        definition = schema['components']['schemas']['Error'] | {'components': schema['components']}
        Draft202012Validator.check_schema(definition)
        Draft202012Validator(definition).validate(invalid.json)
        with ZipFile(BytesIO(response.data)) as archive:
            self.assertEqual(archive.namelist(), ['Notes.txt', 'notes (2).TXT', 'Notes (2) (2).txt', 'Załącznik.bin'])
            self.assertEqual([archive.read(name) for name in archive.namelist()], [content for _, content in originals])
            self.assertIsNone(archive.testzip())
            self.assertTrue(all(not item.is_dir() and item.create_system == 3 for item in archive.infolist()))
        again = self.admin.get(url)
        self.assertEqual(again.data, response.data)
        response.close()
        again.close()

    def test_empty_reply_only_invalid_query_foreign_task_and_current_acl(self):
        task_id, files, url = self.resource()
        self.assertEqual(self.member.get(url).status_code, 404)
        reply = self.member.post(f'{self.base}/{task_id}/comments', json={
            'text': 'Reply', 'operation_id': uuid4().hex}).json['comment_id']
        self.upload(files, 'Reply.txt', b'not part of root', comment_id=reply)
        self.assertEqual(self.member.get(url).status_code, 404)
        self.upload(files, 'Root.txt', b'root')
        for suffix in ('?comment_id=' + str(reply), '?unknown=1', '?x=1&x=2'):
            response = self.member.get(url + suffix)
            self.assertEqual((response.status_code, response.json['code']), (400, 'invalid'))
        other = self.runtime.projects.create(1, {'folder': 'ArchiveOther', 'name': 'Other'})['id']
        self.assertEqual(self.admin.get(url.replace(self.project, other)).status_code, 404)
        self.assertEqual(self.member.get(url.replace(self.project, other)).status_code, 403)
        self.assertEqual(self.admin.get(url.replace(f'/tasks/{task_id}/', '/tasks/999999/')).status_code, 404)
        self.assertEqual(self.guest.get(url).status_code, 401)
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        guest = self.guest.get(url)
        self.assertEqual(guest.status_code, 200, guest.json)
        guest.close()
        fixture.set_guest_policy('Fixture', allow_guest_edit=False)
        self.assertEqual(self.guest.get(url).status_code, 401)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.get(url).status_code, 403)
        self.runtime.projects.assign(1, self.project, 2)
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_users SET is_active=0 WHERE id=2')
        self.assertNotEqual(self.member.get(url).status_code, 200)

    def test_limit_integrity_rollover_and_response_close(self):
        _, files, url = self.resource()
        identity = self.upload(files, 'Root.bin', bytes(range(256)) * 4096)
        captured = []

        def spool(**kwargs):
            result = SpooledTemporaryFile(**(kwargs | {'max_size': 1}))
            captured.append(result)
            return result

        with patch('scriptneko.adapters.task_attachment_archives.SpooledTemporaryFile', side_effect=spool):
            response = self.member.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(captured[-1]._rolled)
            response.get_data()
            response.close()
            self.assertTrue(captured[-1].closed)
            with fixture.data().connection() as conn:
                conn.execute('UPDATE task_attachments SET sha256=? WHERE id=?', ('0' * 64, identity))
            failed = self.member.get(url)
            self.assertEqual((failed.status_code, failed.json['code']), (409, 'conflict'))
            self.assertTrue(captured[-1].closed)
        for name, limit in [('MAX_TASK_ATTACHMENTS', 0), ('MAX_TASK_ATTACHMENT_BYTES', 1), ('MAX_ATTACHMENT_SIZE', 1)]:
            with patch('scriptneko.services.tasks.' + name, limit):
                result = self.member.get(url)
            self.assertEqual((result.status_code, result.json['code']), (413, 'too_large'))

    def test_revoke_or_root_change_during_build_closes_without_partial_delivery(self):
        task_id, files, url = self.resource()
        self.upload(files, 'Root.txt', b'root')
        original = self.runtime.tasks.archives.build
        captured = []

        def revoke(*args, **kwargs):
            spool = original(*args, **kwargs)
            captured.append(spool)
            # A concurrent writer can commit; archive construction owns no writer fence.
            self.runtime.projects.assign(1, self.project, 2, remove=True)
            return spool

        with patch.object(self.runtime.tasks.archives, 'build', side_effect=revoke):
            response = self.member.get(url)
        self.assertEqual(response.status_code, 403, response.json)
        self.assertTrue(captured[-1].closed)
        self.runtime.projects.assign(1, self.project, 2)

        def add_root(*args, **kwargs):
            spool = original(*args, **kwargs)
            captured.append(spool)
            with fixture.data().connection() as conn:
                TasksRepository(conn).add_attachment(task_id, 1, 'Added.txt', b'new', sha256(b'new').hexdigest())
            return spool

        with patch.object(self.runtime.tasks.archives, 'build', side_effect=add_root):
            response = self.member.get(url)
        self.assertEqual((response.status_code, response.json['code']), (409, 'conflict'))
        self.assertTrue(captured[-1].closed)

    def test_storage_and_delivery_failure_close_resources(self):
        _, files, url = self.resource()
        self.upload(files, 'Root.txt', b'root')
        with patch('scriptneko.adapters.task_attachment_archives.SpooledTemporaryFile', side_effect=OSError('private disk path')):
            response = self.member.get(url)
        self.assertEqual((response.status_code, response.json['code']), (503, 'unavailable'))
        self.assertNotIn('private disk path', response.get_data(as_text=True))
        captured = []
        original = self.runtime.tasks.archives.build

        def build(*args, **kwargs):
            spool = original(*args, **kwargs)
            captured.append(spool)
            return spool

        with (patch.object(self.runtime.tasks.archives, 'build', side_effect=build),
              patch('scriptneko.adapters.http.tasks.send_file', side_effect=OSError('Delivery failed'))):
            with self.assertRaises(OSError):
                self.member.get(url)
        self.assertTrue(captured[-1].closed)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'


class AdapterTests(TestCase):
    def build(self, rows, opener, **limits):
        return TaskAttachmentArchive(spool_bytes=1).build(rows, opener,
            **({'max_files': 20, 'max_file_bytes': 8 * 1024 * 1024, 'max_bytes': 32 * 1024 * 1024} | limits))

    def test_portable_flat_names_and_duplicate_reserved_collisions(self):
        names = ['../../escape.txt', 'C:\\private.txt', 'CON.txt', 'con .txt', '\x00\u202etest.txt',
                 '..', 'é.txt', 'e\u0301.txt', 'x' * 180, 'x' * 180, '🙂' * 100 + '.txt', '🙂' * 100 + '.txt']
        rows = [dict(id=index, filename=name, size=1, sha256=sha256(b'x').hexdigest())
                for index, name in enumerate(names, 1)]
        spool = self.build(rows, lambda _: BytesIO(b'x'))
        with spool, ZipFile(spool) as archive:
            actual = archive.namelist()
            self.assertEqual(len(actual), len(set(name.casefold() for name in actual)))
            self.assertTrue(all('/' not in name and '\\' not in name and ':' not in name and 0 < len(name.encode('utf-8')) <= 180 for name in actual))
            self.assertIn('_CON.txt', actual)
            self.assertIn('_con (2).txt', actual)
            self.assertIn('attachment-6', actual)
            self.assertIn('é (2).txt', actual)
            self.assertIn('🙂' * 44 + '.txt', actual)
            self.assertIn('🙂' * 43 + ' (2).txt', actual)
            self.assertTrue(all(archive.read(name) == b'x' for name in actual))

    def test_incremental_read_and_actual_byte_limit_failure_cleanup(self):
        data = bytes(range(256)) * 4096
        rows = [dict(id=1, filename='Bytes.bin', size=len(data), sha256=sha256(data).hexdigest())]
        sources, read_sizes, spools = [], [], []

        class Source(BytesIO):
            def read(self, size=-1):
                read_sizes.append(size)
                return super().read(size)

        def opener(_):
            source = Source(data)
            sources.append(source)
            return source

        def spool(**kwargs):
            result = SpooledTemporaryFile(**kwargs)
            spools.append(result)
            return result

        with patch('scriptneko.adapters.task_attachment_archives.SpooledTemporaryFile', side_effect=spool):
            success = self.build(rows, opener)
            with success, ZipFile(success) as archive:
                self.assertEqual(archive.read('Bytes.bin'), data)
            self.assertTrue(sources[-1].closed)
            self.assertTrue(read_sizes and all(size == 65536 for size in read_sizes))
            # Metadata alone is never allowed to bypass the actual streamed byte bound.
            with self.assertRaises(EditError) as failure:
                self.build([dict(rows[0], size=1)], opener, max_bytes=10)
            self.assertEqual(failure.exception.code, 'too_large')
            self.assertTrue(sources[-1].closed)
            self.assertTrue(spools[-1].closed)
