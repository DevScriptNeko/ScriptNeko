"""Task-owned bytes: permissions, replay, quota, forced download and atomic cleanup."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4
import time

import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.services.edits import Actor, EditError


class Scenarios:
    def setUp(self):
        # Attachment permissions/replay do not exercise cookie age. Preserve
        # their fixture after an original verifier observed a future timestamp.
        self.enterContext(patch('itsdangerous.timed.TimestampSigner.get_timestamp',
                                return_value=int(time.time())))
        TaskFixtures.setUp(self)

    create = TaskFixtures.create

    def resource(self):
        response = self.create()
        self.assertEqual(response.status_code, 200)
        identity = response.json['task_id']
        return identity, f'{self.base}/{identity}/attachments'

    def upload(self, url, client=None, *, filename='Notes.txt', data=b'Synthetic notes', operation=None):
        return (client or self.member).post(url, data={
            'operation_id': operation or uuid4().hex,
            'file': (BytesIO(data), filename),
        }, content_type='multipart/form-data')

    def test_upload_download_replay_delete_and_task_cleanup(self):
        task_id, url = self.resource()
        token = uuid4().hex
        data = b'<script>This is downloaded literally, never rendered inline</script>'
        uploaded = self.upload(url, filename='Załącznik.html', data=data, operation=token)
        self.assertEqual(uploaded.status_code, 200, uploaded.json)
        self.assertEqual(self.upload(url, filename='Załącznik.html', data=data, operation=token).json, uploaded.json)
        row = self.member.get(url).json['attachments'][0]
        self.assertEqual((row['size'], row['filename'], row['can_delete']), (len(data), 'Załącznik.html', True))
        content = self.member.get(f"{url}/{row['id']}/content")
        self.assertEqual(content.data, data)
        self.assertEqual(content.headers['Content-Type'], 'application/octet-stream')
        self.assertTrue(content.headers['Content-Disposition'].startswith('attachment;'))
        self.assertEqual(content.headers['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(content.headers['Cache-Control'], 'no-store')
        changed = self.upload(url, filename='Załącznik.html', data=data + b'changed', operation=token)
        self.assertEqual((changed.status_code, changed.json['code']), (409, 'operation_conflict'))
        deletion = dict(operation_id=uuid4().hex)
        self.assertEqual(self.member.delete(f"{url}/{row['id']}", json=deletion).status_code, 200)
        self.assertEqual(self.member.delete(f"{url}/{row['id']}", json=deletion).status_code, 200)
        self.assertEqual(self.member.get(f"{url}/{row['id']}/content").status_code, 404)
        self.assertEqual(self.member.get(url).json['attachments'], [])
        another = self.upload(url)
        self.assertEqual(another.status_code, 200)
        deletion = dict(expected_revision=0, operation_id=uuid4().hex)
        self.assertEqual(self.admin.delete(f'{self.base}/{task_id}', json=deletion).status_code, 200)
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM task_attachments').fetchone()[0], 0)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM task_activity').fetchone()[0], 0)
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
        self.assertEqual(self.upload(url, filename='Załącznik.html', data=data, operation=token).json, uploaded.json)

    def test_permissions_policy_path_names_and_quota(self):
        task_id, url = self.resource()
        fixture.set_guest_policy('Fixture', allow_guest_edit=True)
        self.assertEqual(self.upload(url, client=self.guest).status_code, 403)
        for filename in ('../escape.txt', 'C:\\private.txt', 'x/y.txt', '..', 'x\x00y.txt'):
            response = self.upload(url, filename=filename)
            self.assertEqual((response.status_code, response.json['code']), (400, 'invalid'), filename)
        self.assertEqual(self.upload(url, data=b'').status_code, 400)
        self.assertEqual(self.upload(url, data=b'x' * (8 * 1024 * 1024 + 1)).status_code, 413)
        fixture.data().patch_project_metadata('Fixture', {'allow_user_uploads': False})
        self.assertEqual(self.upload(url).status_code, 403)
        self.assertEqual(self.upload(url, client=self.admin).status_code, 200)
        fixture.data().patch_project_metadata('Fixture', {'allow_user_uploads': True})
        row = self.admin.get(url).json['attachments'][0]
        self.assertEqual(self.member.delete(f"{url}/{row['id']}", json=dict(operation_id=uuid4().hex)).status_code, 403)
        self.assertEqual(self.guest.get(f"{url}/{row['id']}/content").status_code, 200)
        with patch('scriptneko.services.tasks.MAX_TASK_ATTACHMENTS', 1):
            self.assertEqual(self.upload(url).status_code, 413)
        with patch('scriptneko.services.tasks.MAX_TASK_ATTACHMENT_BYTES', row['size']):
            self.assertEqual(self.upload(url).status_code, 413)
        fixture.set_guest_policy('Fixture', allow_guest_edit=False)
        self.assertEqual(self.guest.get(f"{url}/{row['id']}/content").status_code, 401)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.get(url).status_code, 403)

    def test_active_file_names_are_literal_downloads_without_image_preview(self):
        _, url = self.resource()
        data = b'<svg xmlns="http://www.w3.org/2000/svg"><script>inert-audit-marker</script></svg>'
        for name in ('x.svg', 'x.exe', 'x.bat', 'x.cmd', 'x.ps1', 'x.js', 'x.lnk', 'x.zip', 'x.png.html'):
            with self.subTest(filename=name):
                response = self.upload(url, filename=name, data=data)
                self.assertEqual(response.status_code, 200, response.json)
                resource = url + '/' + str(response.json['attachment_id'])
                content = self.member.get(resource + '/content')
                self.assertEqual(content.data, data)
                self.assertEqual(content.headers['Content-Type'], 'application/octet-stream')
                self.assertTrue(content.headers['Content-Disposition'].startswith('attachment;'))
                self.assertEqual(content.headers['X-Content-Type-Options'], 'nosniff')
                self.assertIn('sandbox', content.headers['Content-Security-Policy'])
                self.assertEqual(self.member.get(resource + '/image').status_code, 404)

    def test_concurrent_same_receipt_foreign_attachment_and_rollback(self):
        task_id, url = self.resource()
        token = uuid4().hex
        service = self.runtime.tasks
        def send():
            return service.upload_attachment(Actor(2), self.project, task_id, token, BytesIO(b'Retry bytes'), 'Retry.txt')
        with ThreadPoolExecutor(max_workers=2) as workers:
            first, second = list(workers.map(lambda _: send(), range(2)))
        self.assertEqual(first, second)
        self.assertEqual(len(self.member.get(url).json['attachments']), 1)
        other = self.create().json['task_id']
        foreign_url = f"{self.base}/{other}/attachments/{first['attachment_id']}"
        self.assertEqual(self.member.get(foreign_url + '/content').status_code, 404)
        self.assertEqual(self.member.delete(foreign_url, json=dict(operation_id=uuid4().hex)).status_code, 404)
        with patch.object(TasksRepository, 'record_activity', side_effect=RuntimeError('Synthetic rollback')):
            with self.assertRaises(RuntimeError):
                self.upload(url, operation=uuid4().hex)
        self.assertEqual(len(self.member.get(url).json['attachments']), 1)
        # Revocation blocks exact replay; receipt is evidence, never authority.
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        with self.assertRaises(EditError):
            send()


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
