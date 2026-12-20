"""Atomic post media and explicit reactions on isolated local/team installations."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from jsonschema import Draft202012Validator
from PIL import Image

import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.adapters.persistence.package_people import create_person, attribute
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.services.edits import Actor


def image_bytes(kind='PNG'):
    stream = BytesIO()
    first = Image.new('RGB', (400, 200), '#8673fa')
    if kind == 'GIF':
        first.save(stream, format=kind, save_all=True, append_images=[Image.new('RGB', first.size, '#e19abb')], duration=100, loop=0)
    else:
        first.save(stream, format=kind)
    return stream.getvalue()


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create

    def multipart(self, url, command, files, client=None):
        return (client or self.member).post(url, data={'command': json.dumps(command),
            'files': [(BytesIO(data), name) for name, data in files]}, content_type='multipart/form-data')

    def test_root_and_empty_gif_reply_own_bytes_previews_schema_and_cascade(self):
        command = dict(command_version=2, title='Media task', body='Plain 😀 text', labels=['Test'], operation_id=uuid4().hex)
        saved = self.multipart(self.base, command, [('Cover.png', image_bytes()), ('Archive.zip', b'ZIP data')])
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(len(saved.json['attachment_ids']), 2)
        url = self.base + '/' + str(saved.json['task_id'])
        root = self.member.get(url).json['task']
        self.assertEqual([item['filename'] for item in root['attachments']], ['Cover.png', 'Archive.zip'])
        self.assertEqual([item['is_image'] for item in root['attachments']], [True, False])
        gif = image_bytes('GIF')
        reply = self.multipart(url + '/comments', dict(text='', operation_id=uuid4().hex), [('Motion.gif', gif)])
        self.assertEqual(reply.status_code, 200, reply.json)
        self.assertEqual(len(self.member.get(url).json['task']['attachments']), 2)
        comment = self.member.get(url + '/comments').json['comments'][0]
        self.assertEqual(comment['body'], '')
        media = comment['attachments'][0]
        self.assertEqual(media['comment_id'], comment['id'])
        self.assertEqual(media['media_type'], 'image/gif')
        path = url + '/attachments/' + str(media['id'])
        thumb = self.member.get(path + '/thumbnail')
        self.assertEqual(thumb.status_code, 200, thumb.json)
        self.assertEqual(thumb.mimetype, 'image/webp')
        with Image.open(BytesIO(thumb.data)) as image:
            self.assertLessEqual(max(image.size), 256)
        with patch.object(self.runtime.tasks.media, 'prepare', side_effect=AssertionError('Verified preview must not decode again')):
            preview = self.member.get(path + '/preview')
        self.assertEqual(preview.data, gif)
        self.assertEqual(preview.mimetype, 'image/gif')
        self.assertTrue(preview.headers['Content-Disposition'].startswith('inline;'))
        self.assertEqual(preview.headers['Cache-Control'], 'no-store')
        with fixture.data().connection() as conn:
            conn.execute('UPDATE task_attachments SET media_type=NULL WHERE id=?', (media['id'],))
        with patch.object(self.runtime.tasks.media, 'prepare', wraps=self.runtime.tasks.media.prepare) as decode:
            legacy = self.member.get(path + '/preview')
        decode.assert_called_once()
        self.assertEqual(legacy.data, gif)
        archive = url + '/attachments/' + str(root['attachments'][1]['id'])
        self.assertEqual(self.member.get(archive + '/preview').status_code, 404)
        self.assertTrue(self.member.get(archive + '/content').headers['Content-Disposition'].startswith('attachment;'))
        schema = json.loads((Path(__file__).parents[1] / 'schemas/tasks.openapi.json').read_text(encoding='utf8'))
        for name, value in [('Task', root), ('Comment', comment), ('Mutation', saved.json), ('Mutation', reply.json)]:
            Draft202012Validator(schema | {'$ref': '#/components/schemas/' + name}).validate(value)
        with fixture.data().connection() as conn:
            conn.execute('DELETE FROM translator_task_comments WHERE id=?', (comment['id'],))
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM task_attachments').fetchone()[0], 2)
            self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])

    def test_multi_file_receipt_concurrency_changes_and_atomic_rollback(self):
        command = dict(command_version=2, title='One command', operation_id=uuid4().hex)
        def create():
            return self.runtime.tasks.mutate(Actor(2), self.project, 'create', command,
                files=((BytesIO(b'first'), 'First.txt'), (BytesIO(b'second'), 'Second.zip')))
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(lambda _: create(), range(2)))
        self.assertEqual(first, second)
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translator_tasks').fetchone()[0], 1)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM task_attachments').fetchone()[0], 2)
        changed = self.multipart(self.base, command, [('First.txt', b'changed'), ('Second.zip', b'second')])
        self.assertEqual((changed.status_code, changed.json['code']), (409, 'operation_conflict'))
        token = uuid4().hex
        with patch.object(TasksRepository, 'record', side_effect=RuntimeError('Receipt failed')):
            with self.assertRaises(RuntimeError):
                self.multipart(self.base, dict(command, operation_id=token), [('Rollback.txt', b'rollback')])
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translator_tasks').fetchone()[0], 1)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM task_attachments').fetchone()[0], 2)
            self.assertIsNone(conn.execute('SELECT 1 FROM task_operations WHERE operation_id=?', (token,)).fetchone())

    def test_reply_quota_rollback_and_attachment_parent_foreign_key(self):
        saved = self.create()
        task = saved.json['task_id']
        url = self.base + '/' + str(task)
        with patch('scriptneko.services.tasks.MAX_TASK_ATTACHMENT_BYTES', 3):
            failed = self.multipart(url + '/comments', dict(text='Reply', operation_id=uuid4().hex), [('Big.txt', b'1234')])
        self.assertEqual(failed.status_code, 413)
        self.assertEqual(self.member.get(url + '/comments').json['total'], 0)
        one = self.member.post(url + '/comments', json=dict(text='Reply', operation_id=uuid4().hex)).json['comment_id']
        other = self.create(title='Other').json['task_id']
        foreign = self.member.post(self.base + '/' + str(other) + '/comments', json=dict(text='Other', operation_id=uuid4().hex)).json['comment_id']
        response = self.member.post(url + '/attachments', data=dict(file=(BytesIO(b'X'), 'X.txt'), comment_id=str(foreign), operation_id=uuid4().hex))
        self.assertEqual(response.status_code, 404)
        good = self.member.post(url + '/attachments', data=dict(file=(BytesIO(b'X'), 'X.txt'), comment_id=str(one), operation_id=uuid4().hex))
        self.assertEqual(good.status_code, 200, good.json)
        with fixture.data().connection() as conn:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute('UPDATE task_attachments SET comment_id=? WHERE id=?', (foreign, good.json['attachment_id']))

    def test_desired_reaction_replay_concurrency_independent_root_reply_and_rollback(self):
        task = self.create().json['task_id']
        url = self.base + '/' + str(task)
        reply = self.member.post(url + '/comments', json=dict(text='Thanks 😀', operation_id=uuid4().hex)).json['comment_id']
        command = dict(reaction='👍', operation_id=uuid4().hex)
        def react():
            return self.runtime.tasks.reaction_command(Actor(2), self.project, task, None, command)
        with ThreadPoolExecutor(max_workers=2) as pool:
            one, two = list(pool.map(lambda _: react(), range(2)))
        self.assertEqual(one, two)
        self.assertEqual(one['reactions'][0]['count'], 1)
        self.assertEqual(self.member.post(url + '/reactions', json=dict(command, reaction='❤️')).status_code, 409)
        root = self.admin.post(url + '/reactions', json=dict(reaction='❤️', operation_id=uuid4().hex))
        self.assertEqual(root.status_code, 200, root.json)
        child_url = url + '/comments/' + str(reply) + '/reactions'
        child = self.member.post(child_url, json=dict(reaction='😂', operation_id=uuid4().hex))
        self.assertEqual(child.status_code, 200, child.json)
        self.assertEqual(self.member.get(url).json['task']['revision'], 0)
        self.assertEqual([item['reaction'] for item in self.member.get(url + '/comments').json['comments'][0]['reactions']], ['😂'])
        token = uuid4().hex
        with patch.object(TasksRepository, 'record', side_effect=RuntimeError('Receipt failed')):
            with self.assertRaises(RuntimeError):
                self.member.post(url + '/reactions', json=dict(reaction='😮', operation_id=token))
        root = self.member.get(url).json['task']['reactions']
        self.assertEqual([item['reaction'] for item in root], ['👍', '❤️'])
        cleared = self.member.post(url + '/reactions', json=dict(reaction=None, operation_id=uuid4().hex))
        self.assertEqual([item['reaction'] for item in cleared.json['reactions']], ['❤️'])
        self.assertEqual(self.member.get(child_url + '?reaction=😂').json['total'], 1)

    def test_historical_people_mapped_to_same_account_preserve_evidence_until_explicit_change(self):
        task = self.create().json['task_id']; url = self.base + '/' + str(task)
        with fixture.data().connection() as conn:
            for label, reaction in [('Old One', '👍'), ('Old Two', '❤️')]:
                person = create_person(conn, self.project, label, uuid4().hex, 2)
                identity = conn.execute("INSERT INTO task_post_reactions(task_id,user_id,username,reaction,origin) VALUES (?,?,?,?, 'historical')", (task, 2, label, reaction)).lastrowid
                attribute(conn, 'task_post_reactions', identity, 'user_id', person)
        aggregate = self.member.get(url).json['task']['reactions']
        self.assertEqual([item['count'] for item in aggregate], [1, 1])
        self.assertEqual([item['users'][0]['username'] for item in aggregate], ['Old One', 'Old Two'])
        self.assertTrue(all(item['mine'] for item in aggregate))
        replaced = self.member.post(url + '/reactions', json=dict(reaction='🎉', operation_id=uuid4().hex))
        self.assertEqual([(item['reaction'], item['count']) for item in replaced.json['reactions']], [('🎉', 1)])
        with fixture.data().connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM package_attributions WHERE table_name='task_post_reactions'").fetchone()[0], 0)
            conn.execute('DELETE FROM browser_sessions WHERE user_id=2')
            conn.execute('DELETE FROM translator_users WHERE id=2')
        evidence = self.admin.get(url).json['task']['reactions']
        self.assertEqual(evidence[0]['users'][0], dict(user_id=None, username='fixture-member'))


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = 'team'


class MigrationTests(TestCase):
    def test_v43_attachment_identity_bytes_provenance_and_sequence_survive_upgrade(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / 'data.sqlite'
            migrate(path, migrations=MIGRATIONS[:-1])
            with connect(path) as conn:
                conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES ('p','Fixture','fixture','{}')")
                task = TasksRepository(conn).create('p', None, dict(title='Task',body='Body',category='other',
                    assigned_to=None,assign_everyone=False,document_id=None,entry_id=None))
                attachment = conn.execute("INSERT INTO task_attachments(task_id,filename,size,sha256,content) VALUES (?,'Old.txt',3,'digest',?)", (task,b'old')).lastrowid
                person = create_person(conn, 'p', 'Old author', 'source')
                attribute(conn, 'task_attachments', attachment, 'user_id', person)
                conn.execute("UPDATE sqlite_sequence SET seq=99 WHERE name='task_attachments'")
            conn.close()
            self.assertEqual(migrate(path), 1)
            with connect(path) as conn:
                row = conn.execute('SELECT * FROM task_attachments').fetchone()
                self.assertEqual((row['id'],row['content'],row['comment_id'],row['media_type']), (attachment,b'old',None,None))
                self.assertEqual(conn.execute("SELECT seq FROM sqlite_sequence WHERE name='task_attachments'").fetchone()[0], 99)
                self.assertEqual(conn.execute('SELECT person_id FROM package_attributions').fetchone()[0], person)
                self.assertEqual(list(conn.execute('PRAGMA foreign_key_check')), [])
            conn.close()
