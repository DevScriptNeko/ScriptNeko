"""Independent real-HTTP post-media authority, parser and bounded-name checks."""
from io import BytesIO
import json
import sqlite3
from uuid import uuid4

from PIL import Image
from werkzeug.datastructures import MultiDict

import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures


def picture(format='PNG', frames=1):
    images = [Image.new('RGB', (1200, 600), color) for color in ('navy', 'purple')[:frames]]
    output = BytesIO()
    images[0].save(output, format, save_all=frames > 1, append_images=images[1:], duration=120, loop=0)
    return output.getvalue()


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create

    def post(self, url, command, files, client=None):
        return (client or self.admin).post(url, data={
            'command': json.dumps(command),
            'files': [(BytesIO(content), filename) for filename, content in files],
        }, content_type='multipart/form-data')

    def resource(self, client=None, files=()):
        command = dict(command_version=2, title='Independent post media', body='😀 <script>literal</script>',
                       operation_id=uuid4().hex, labels=['Review'])
        result = self.post(self.base, command, files, client)
        self.assertEqual(result.status_code, 200, result.json)
        identity = result.json['task_id']
        return identity, self.base + '/' + str(identity), result.json

    def reply(self, url, client=None, files=()):
        result = self.post(url + '/comments', dict(text='Reply 😀', operation_id=uuid4().hex), files, client)
        self.assertEqual(result.status_code, 200, result.json)
        return result.json['comment_id'], result.json

    def test_verified_media_preview_derivative_download_and_unknown_bytes(self):
        original, animation = picture(), picture('GIF', 2)
        task_id, url, _ = self.resource(files=(('scene.png', original), ('animation.gif', animation),
                                       ('Notes <img src=x>.zip', b'<script>opaque file</script>')))
        task = self.admin.get(url).json['task']
        self.assertEqual(task['body'], '😀 <script>literal</script>')
        self.assertEqual(len(task['attachments']), 3)
        for row in task['attachments']:
            endpoint = f"{url}/attachments/{row['id']}"
            download = self.member.get(endpoint + '/content')
            self.assertEqual(download.status_code, 200, download.json)
            self.assertEqual(download.headers['Content-Type'], 'application/octet-stream')
            self.assertTrue(download.headers['Content-Disposition'].startswith('attachment;'))
            self.assertEqual(download.headers['X-Content-Type-Options'], 'nosniff')
            self.assertEqual(download.headers['Cache-Control'], 'no-store')
            if row['filename'].endswith('.zip'):
                self.assertFalse(row['is_image'])
                self.assertEqual(self.member.get(endpoint + '/thumbnail').status_code, 404)
                self.assertEqual(self.member.get(endpoint + '/preview').status_code, 404)
                continue
            preview = self.member.get(endpoint + '/preview')
            self.assertEqual(preview.status_code, 200)
            self.assertEqual(preview.data, animation if row['filename'].endswith('.gif') else original)
            self.assertEqual(preview.headers['X-Content-Type-Options'], 'nosniff')
            self.assertIn("default-src 'none'", preview.headers['Content-Security-Policy'])
            thumbnail = self.member.get(endpoint + '/thumbnail')
            self.assertEqual(thumbnail.status_code, 200)
            self.assertEqual(thumbnail.headers['Content-Type'], 'image/webp')
            with Image.open(BytesIO(thumbnail.data)) as decoded:
                self.assertEqual(decoded.size, (256, 128))
                self.assertEqual(getattr(decoded, 'n_frames', 1), 1)
        # Pre-V44 rows have no verification marker. They receive the full decoder
        # check before inline serving; reads neither certify nor rewrite them.
        with fixture.data().connection() as conn:
            conn.execute('UPDATE task_attachments SET media_type=NULL WHERE task_id=?', (task_id,))
        for row in task['attachments'][:2]:
            endpoint = f"{url}/attachments/{row['id']}"
            historical = self.member.get(endpoint + '/preview')
            self.assertEqual(historical.status_code, 200)
            self.assertEqual(historical.data, animation if row['filename'].endswith('.gif') else original)
            self.assertEqual(self.member.get(endpoint + '/thumbnail').status_code, 200)
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM task_attachments WHERE task_id=? AND media_type IS NULL',
                                          (task_id,)).fetchone()[0], 3)
        # A filename/MIME claim never turns a document into an inline raster.
        for filename, content in (('fake.png', b'<svg onload="alert(1)"/>'), ('broken.gif', b'GIF89a' + b'x' * 30)):
            before = len(self.admin.get(url).json['task']['attachments'])
            rejected = self.post(url + '/comments', dict(text='Must roll back', operation_id=uuid4().hex), ((filename, content),))
            self.assertEqual(rejected.status_code, 400, rejected.json)
            self.assertEqual(self.admin.get(url + '/comments').json['total'], 0)
            self.assertEqual(len(self.admin.get(url).json['task']['attachments']), before)

    def test_foreign_parent_authority_and_revocation_apply_to_all_media_and_receipts(self):
        _, url, _ = self.resource()
        reply_id, receipt = self.reply(url, self.member, (('reply.png', picture()),))
        attachment_id = receipt['attachment_ids'][0]
        _, other_url, _ = self.resource()
        for suffix in ('content', 'thumbnail', 'preview'):
            self.assertEqual(self.admin.get(f'{other_url}/attachments/{attachment_id}/{suffix}').status_code, 404)
        command = dict(reaction='👍', operation_id=uuid4().hex)
        endpoint = f'{url}/comments/{reply_id}/reactions'
        saved = self.member.post(endpoint, json=command)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(self.member.post(endpoint, json=command).json, saved.json)
        self.assertEqual(self.member.post(f'{other_url}/comments/{reply_id}/reactions', json=dict(command, operation_id=uuid4().hex)).status_code, 404)
        self.assertEqual(self.admin.get(other_url + f'/comments/{reply_id}/reactions?reaction=👍').status_code, 404)
        self.assertEqual(self.admin.post(other_url + '/attachments', data={
            'operation_id': uuid4().hex, 'comment_id': str(reply_id), 'file': (BytesIO(picture()), 'foreign.png'),
        }, content_type='multipart/form-data').status_code, 404)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.post(endpoint, json=command).status_code, 403)
        self.assertEqual(self.member.get(endpoint + '?reaction=👍').status_code, 403)
        for suffix in ('content', 'thumbnail', 'preview'):
            self.assertEqual(self.member.get(f'{url}/attachments/{attachment_id}/{suffix}').status_code, 403)

    def test_parser_rejects_ambiguous_multipart_json_and_untrusted_fields_without_side_effects(self):
        valid = dict(command_version=2, title='Parser task', operation_id=uuid4().hex)
        malformed = (
            MultiDict([('command', json.dumps(valid)), ('command', json.dumps(valid))]),
            MultiDict([('command', json.dumps(valid)), ('other', 'forged')]),
            MultiDict([('command', '{"title":"A","title":"B","operation_id":"' + uuid4().hex + '"}')]),
            MultiDict([('command', '{"title":"A","progress":NaN,"operation_id":"' + uuid4().hex + '"}')]),
            MultiDict([('command', json.dumps(valid)), ('file', (BytesIO(b'not accepted'), 'bad.txt'))]),
        )
        for fields in malformed:
            result = self.admin.post(self.base, data=fields, content_type='multipart/form-data')
            self.assertEqual(result.status_code, 400, result.json)
        for extra in ({'created_by': 2}, {'user_id': 2}, {'attachments': []}, {'comment_id': 4}):
            result = self.post(self.base, valid | extra, (('test.txt', b'text'),))
            self.assertEqual(result.status_code, 400, result.json)
        with fixture.data().connection() as conn:
            for table in ('translator_tasks', 'translator_task_comments', 'task_attachments', 'task_operations', 'task_post_reactions'):
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], 0)

    def test_popular_reactions_preserve_historical_nicknames_with_bounded_pagination(self):
        task_id, url, _ = self.resource()
        labels = [f'Historical {index:03} <img src=x>' for index in range(121)]
        with fixture.data().connection() as conn:
            conn.executemany('''INSERT INTO task_post_reactions(task_id,user_id,username,reaction,origin)
                VALUES (?,NULL,?,'👍','historical')''', [(task_id, label) for label in labels])
        aggregate = self.member.get(url).json['task']['reactions'][0]
        self.assertEqual((aggregate['count'], aggregate['mine'], aggregate['users_truncated']), (121, False, True))
        self.assertEqual([row['username'] for row in aggregate['users']], labels[:50])
        collected = []
        for offset in (0, 50, 100):
            page = self.member.get(url + '/reactions', query_string={'reaction': '👍', 'limit': 50, 'offset': offset})
            self.assertEqual(page.status_code, 200, page.json)
            self.assertEqual((page.json['total'], page.json['offset'], page.json['limit']), (121, offset, 50))
            self.assertLessEqual(len(page.json['users']), 50)
            self.assertLess(len(page.data), 20000)
            collected.extend(row['username'] for row in page.json['users'])
        self.assertEqual(collected, labels)
        for query in ('reaction=👍&limit=51', 'reaction=👍&offset=1000001', 'reaction=👍&limit=1&limit=2',
                      'reaction=👍&offset=-1', 'reaction=x', 'reaction=👍&user_id=1'):
            self.assertEqual(self.member.get(url + '/reactions?' + query).status_code, 400, query)
        for forged in (dict(reaction='👍', user_id=1), dict(reaction=True), dict(reaction='<script>')):
            self.assertEqual(self.member.post(url + '/reactions', json=dict(forged, operation_id=uuid4().hex)).status_code, 400)

    def test_database_rejects_cross_task_reply_attachment_and_reaction_graphs(self):
        task_id, url, _ = self.resource()
        reply_id, _ = self.reply(url)
        other_task, _, _ = self.resource()
        with fixture.data().connection() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('''INSERT INTO task_attachments(task_id,comment_id,user_id,filename,size,sha256,content)
                    VALUES (?,?,1,'x.txt',1,?,?)''', (other_task, reply_id, 'a' * 64, b'x'))
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('''INSERT INTO task_post_reactions(task_id,comment_id,user_id,username,reaction)
                    VALUES (?,?,1,'forged','👍')''', (other_task, reply_id))
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translator_tasks WHERE id=?', (task_id,)).fetchone()[0], 1)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
