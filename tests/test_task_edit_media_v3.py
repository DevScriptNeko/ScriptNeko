"""Atomic task edits with files: CAS, receipts, access and complete rollback."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures
from test_task_posts_v3 import image_bytes
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.services.edits import Actor


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create

    def edit(self, url, command, files=(), client=None):
        return (client or self.member).patch(url, data={
            'command': json.dumps(command),
            'files': [(BytesIO(data), name) for name, data in files],
        }, content_type='multipart/form-data')

    def task(self):
        identity = self.create(body='Original post').json['task_id']
        return identity, f'{self.base}/{identity}'

    def snapshot(self, identity):
        with fixture.data().connection() as conn:
            return (
                dict(conn.execute('SELECT * FROM translator_tasks WHERE id=?', (identity,)).fetchone()),
                [dict(row) for row in conn.execute('SELECT * FROM task_attachments WHERE task_id=? ORDER BY id', (identity,))],
                [dict(row) for row in conn.execute('SELECT * FROM task_activity WHERE task_id=? ORDER BY id', (identity,))],
                [dict(row) for row in conn.execute('SELECT * FROM task_operations ORDER BY operation_id')],
            )

    def test_metadata_images_archive_and_existing_files_commit_once(self):
        identity, url = self.task()
        before = self.member.post(url + '/attachments', data={
            'file': (BytesIO(b'Existing'), 'Existing.txt'), 'operation_id': uuid4().hex,
        }).json['attachment_id']
        command = dict(title='Updated task', body='New description 😀', priority='high',
                       expected_revision=0, operation_id=uuid4().hex)
        files = [('Image.png', image_bytes()), ('Archive.zip', b'Archive data')]
        saved = self.edit(url, command, files)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(saved.json['revision'], 1)
        self.assertEqual(len(set(saved.json['attachment_ids'])), 2)
        row = self.member.get(url).json['task']
        self.assertEqual((row['title'], row['body'], row['priority']), ('Updated task', 'New description 😀', 'high'))
        self.assertEqual([item['filename'] for item in row['attachments']], ['Existing.txt', 'Image.png', 'Archive.zip'])
        self.assertEqual(row['attachments'][0]['id'], before)
        self.assertTrue(all(item['comment_id'] is None for item in row['attachments']))
        self.assertEqual([item['is_image'] for item in row['attachments']], [False, True, False])
        state = self.snapshot(identity)
        new_activity = [json.loads(item['changes']) for item in state[2] if item['revision'] == 1]
        self.assertEqual([item['attachment']['after']['filename'] for item in new_activity if 'attachment' in item],
                         ['Image.png', 'Archive.zip'])
        schema = json.loads((Path(__file__).parents[1] / 'schemas/tasks.openapi.json').read_text(encoding='utf8'))
        Draft202012Validator(schema | {'$ref': '#/components/schemas/Mutation'}).validate(saved.json)
        Draft202012Validator(schema | {'$ref': '#/components/schemas/Task'}).validate(row)
        multipart = schema['paths']['/api/v1/projects/{project_id}/tasks/{task_id}']['patch']['requestBody']['content']['multipart/form-data']['schema']
        Draft202012Validator(multipart).validate(dict(command=json.dumps(command), files=['binary', 'binary']))
        # The JSON representation uses the identical metadata command and CAS rules.
        result = self.member.patch(url, json=dict(progress=30, expected_revision=1, operation_id=uuid4().hex))
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(len(self.member.get(url).json['task']['attachments']), 3)

    def test_concurrent_exact_retry_binds_bytes_and_uses_receipt_after_newer_edit(self):
        identity, url = self.task()
        command = dict(body='Updated atomically', expected_revision=0, operation_id=uuid4().hex)
        files = [('One.txt', b'one'), ('Two.zip', b'two')]
        def send():
            return self.runtime.tasks.mutate(Actor(2), self.project, 'update', command, identity,
                files=tuple((BytesIO(data), name) for name, data in files))
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(lambda _: send(), range(2)))
        self.assertEqual(first, second)
        self.assertEqual(self.member.get(url).json['task']['revision'], 1)
        newer = self.member.patch(url, json=dict(body='A later edit', expected_revision=1, operation_id=uuid4().hex))
        self.assertEqual(newer.status_code, 200, newer.json)
        self.assertEqual(self.edit(url, command, files).json, first)
        self.assertEqual(len(self.member.get(url).json['task']['attachments']), 2)
        for changed in ([('One.txt', b'changed'), files[1]], list(reversed(files)), [('Other.txt', b'one'), files[1]]):
            conflict = self.edit(url, command, changed)
            self.assertEqual((conflict.status_code, conflict.json['code']), (409, 'operation_conflict'))
        self.assertEqual(self.member.get(url).json['task']['body'], 'A later edit')
        fixture.data().patch_project_metadata('Fixture', {'allow_user_uploads': False})
        self.assertEqual(self.edit(url, command, files).status_code, 403)
        fixture.data().patch_project_metadata('Fixture', {'allow_user_uploads': True})
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.edit(url, command, files).status_code, 403)

    def test_stale_revision_invalid_images_quota_and_receipt_failures_leave_no_partial_edit(self):
        identity, url = self.task()
        baseline = self.snapshot(identity)
        command = dict(title='Do not partially save', body='New body', expected_revision=0, operation_id=uuid4().hex)
        corrupt = self.edit(url, command, [('Valid.txt', b'valid'), ('Broken.png', b'not an image')])
        self.assertEqual(corrupt.status_code, 400, corrupt.json)
        self.assertEqual(self.snapshot(identity), baseline)
        with patch('scriptneko.services.tasks.MAX_TASK_ATTACHMENT_BYTES', 3):
            too_large = self.edit(url, command, [('TooBig.txt', b'1234')])
        self.assertEqual(too_large.status_code, 413, too_large.json)
        self.assertEqual(self.snapshot(identity), baseline)
        # Quota is also evaluated against already committed task/reply files,
        # after the metadata update inside the transaction.
        self.member.post(url + '/attachments', data={
            'file': (BytesIO(b'existing'), 'Existing.txt'), 'operation_id': uuid4().hex})
        baseline = self.snapshot(identity)
        with patch('scriptneko.services.tasks.MAX_TASK_ATTACHMENTS', 1):
            over_quota = self.edit(url, command, [('Additional.txt', b'file')])
        self.assertEqual(over_quota.status_code, 413, over_quota.json)
        self.assertEqual(self.snapshot(identity), baseline)
        for method in ('add_attachment', 'record'):
            with patch.object(TasksRepository, method, side_effect=RuntimeError('Synthetic transaction failure')):
                with self.assertRaises(RuntimeError):
                    self.edit(url, command, [('Additional.txt', b'file')])
            self.assertEqual(self.snapshot(identity), baseline)
        newer = self.member.patch(url, json=dict(status='in_progress', expected_revision=0, operation_id=uuid4().hex))
        self.assertEqual(newer.status_code, 200, newer.json)
        baseline = self.snapshot(identity)
        conflict = self.edit(url, command, [('Additional.txt', b'file')])
        self.assertEqual((conflict.status_code, conflict.json['code']), (409, 'conflict'))
        self.assertEqual(self.snapshot(identity), baseline)

    def test_guest_uploads_disabled_and_multipart_boundary_validation(self):
        identity, url = self.task()
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        command = dict(status='in_progress', expected_revision=0, operation_id=uuid4().hex)
        self.assertEqual(self.edit(url, command, [('File.txt', b'bytes')], client=self.guest).status_code, 403)
        fixture.data().patch_project_metadata('Fixture', {'allow_user_uploads': False})
        self.assertEqual(self.edit(url, command, [('File.txt', b'bytes')]).status_code, 403)
        self.assertEqual(self.edit(url, command, [('File.txt', b'bytes')], client=self.admin).status_code, 200)
        # Metadata-only writes do not require the upload permission.
        plain = self.member.patch(url, json=dict(command, expected_revision=1, operation_id=uuid4().hex))
        self.assertEqual(plain.status_code, 200, plain.json)
        baseline = self.snapshot(identity)
        for fields in (
            {'command': json.dumps(command), 'extra': 'unexpected'},
            {'command': [json.dumps(command), json.dumps(command)]},
            {'command': '{"status":"todo","status":"resolved"}'},
            {'command': '{"progress":NaN}'},
            {'command': 'x' * (512 * 1024 + 1)},
        ):
            bad = self.member.patch(url, data=fields, content_type='multipart/form-data')
            self.assertIn(bad.status_code, (400, 413), bad.json)
            self.assertEqual(self.snapshot(identity), baseline)
        query = self.edit(url + '?comment_id=1', command, [('File.txt', b'bytes')])
        self.assertEqual(query.status_code, 400)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
