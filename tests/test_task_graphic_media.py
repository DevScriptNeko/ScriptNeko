"""Tasks reference authorized immutable graphics versions without copying uploads."""
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
from zipfile import ZipFile

from jsonschema import Draft202012Validator

import test_plugin_app as fixture
from test_project_graphics import png
from scriptneko.services.edits import Actor, EditError


class TaskGraphicMediaTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project = fixture.project_id('Fixture')
        fixture.set_project_features('Fixture', allow_graphics=True)
        self.runtime.projects.assign(1, self.project, 2, roles=['graphics_editor'])
        self.graphics = self.runtime.project_graphics
        self.admin, self.member = Actor(1), Actor(2)
        self.client = self.runtime.app.test_client()
        fixture.authenticate(self.client)
        self.schema = json.loads((Path(__file__).parents[1] / 'schemas/tasks.openapi.json').read_text(encoding='utf-8'))

    def asset(self):
        return self.graphics.import_asset(self.admin, self.project,
            dict(operation_id=uuid4().hex, name='Main menu'), BytesIO(png()), 'menu.png')

    def task(self, graphic, version_id=None):
        command = dict(operation_id=uuid4().hex, task=dict(title='Review image', assign_everyone=True))
        if version_id:
            command['version_id'] = version_id
        return self.graphics.task(self.admin, self.project, graphic['id'], command)['link']['task_id']

    def detail(self, task_id, actor=None):
        return self.runtime.tasks.read(actor or self.admin, self.project, task_id)['task']

    def counts(self):
        with fixture.data().connection() as conn:
            return tuple(conn.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                for table in ('task_attachments', 'project_graphic_blobs', 'project_graphic_versions'))

    def test_source_reference_has_media_metadata_and_never_copies_image_bytes(self):
        created = self.asset()
        before = self.counts()
        task_id = self.task(created['graphic'])
        task = self.detail(task_id)
        self.assertEqual(self.counts(), before)
        self.assertEqual(task['attachments'], [])
        media = task['graphic_links'][0]['media']
        self.assertEqual(media['version_id'], created['version']['id'])
        self.assertEqual((media['filename'], media['mime'], media['width'], media['height']),
                         ('menu.png', 'image/png', 12, 8))
        self.assertEqual(media['size'], len(png()))
        self.assertEqual(media['project_id'], self.project)
        self.assertFalse(media['stale'])
        page = self.runtime.tasks.list_attachments(self.member, self.project, task_id)
        self.assertEqual(page['graphic_links'], task['graphic_links'])
        self.assertEqual(page['attachments'], [])
        for name, value in (('Task', task), ('TaskAttachments', page)):
            Draft202012Validator(self.schema | {'$ref': '#/components/schemas/' + name}).validate(value)
        url = f'/api/v1/projects/{self.project}/graphics/{created["graphic"]["id"]}/versions/{media["version_id"]}'
        self.assertEqual(self.client.get(url + '/download').data, png())
        self.assertEqual(self.client.get(url + '/thumbnail').headers['Content-Type'], 'image/webp')

    def test_pinned_localized_reference_survives_source_change_and_archive_with_stale_metadata(self):
        created = self.asset()
        graphic = created['graphic']
        localized = self.graphics.upload_version(self.admin, self.project, graphic['id'],
            dict(operation_id=uuid4().hex, expected_revision=graphic['revision'], kind='localized',
                 locale='pl', source_version_id=graphic['current_source_version_id']),
            BytesIO(png('blue')), 'menu-pl.png')
        task_id = self.task(graphic, localized['version']['id'])
        before = self.counts()
        self.assertEqual(self.detail(task_id)['graphic_links'][0]['media']['version_id'], localized['version']['id'])
        changed = self.graphics.upload_version(self.admin, self.project, graphic['id'],
            dict(operation_id=uuid4().hex, expected_revision=localized['graphic']['revision'], kind='source'),
            BytesIO(png('green')), 'menu-new.png')
        link = self.detail(task_id)['graphic_links'][0]
        self.assertEqual(link['media']['version_id'], localized['version']['id'])
        self.assertEqual(link['version_id'], localized['version']['id'])
        self.assertTrue(link['media']['stale'])
        self.assertEqual(self.graphics.image(self.member, self.project, graphic['id'], link['media']['version_id'], 'download')[0], png('blue'))
        archived = self.graphics.archive(self.admin, self.project, graphic['id'],
            dict(operation_id=uuid4().hex, expected_revision=changed['graphic']['revision'], archived=True))
        self.assertTrue(archived['graphic']['archived'])
        self.assertTrue(self.detail(task_id)['graphic_links'][0]['archived'])
        self.assertEqual(self.counts(), (before[0], before[1] + 1, before[2] + 1))

    def test_unpinned_reference_tracks_current_source_without_creating_task_upload(self):
        created = self.asset()
        task_id = self.task(created['graphic'])
        changed = self.graphics.upload_version(self.admin, self.project, created['graphic']['id'],
            dict(operation_id=uuid4().hex, expected_revision=created['graphic']['revision'], kind='source'),
            BytesIO(png('green')), 'menu-new.png')
        link = self.detail(task_id)['graphic_links'][0]
        self.assertIsNone(link['version_id'])
        self.assertEqual(link['media']['version_id'], changed['version']['id'])
        self.assertEqual(self.counts(), (0, 2, 2))

    def test_disabled_and_revoked_accounts_do_not_receive_media_metadata_or_image_bytes(self):
        created = self.asset()
        task_id = self.task(created['graphic'])
        fixture.set_project_features('Fixture', allow_graphics=False)
        self.assertEqual(self.detail(task_id)['graphic_links'], [])
        self.assertEqual(self.runtime.tasks.list_attachments(self.member, self.project, task_id)['graphic_links'], [])
        url = f'/api/v1/projects/{self.project}/graphics/{created["graphic"]["id"]}/versions/{created["version"]["id"]}/preview'
        self.assertEqual(self.client.get(url).status_code, 409)
        fixture.set_project_features('Fixture', allow_graphics=True)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        with self.runtime.tasks.work() as work:
            self.assertEqual(work.tasks.graphic_links(self.project, task_id, 2), [])
            self.assertEqual(work.tasks.graphic_links(self.project, task_id, None), [])
        with self.assertRaises(EditError):
            self.graphics.image(self.member, self.project, created['graphic']['id'], created['version']['id'])
        with fixture.data().connection() as conn:
            conn.execute('UPDATE translator_users SET is_active=0 WHERE id=1')
        with self.runtime.tasks.work() as work:
            self.assertEqual(work.tasks.graphic_links(self.project, task_id, 1), [])

    def test_purge_removes_reference_projection_and_denies_all_binary_representations(self):
        created = self.asset()
        graphic = created['graphic']
        task_id = self.task(graphic, created['version']['id'])
        archived = self.graphics.archive(self.admin, self.project, graphic['id'],
            dict(operation_id=uuid4().hex, expected_revision=graphic['revision'], archived=True))
        self.graphics.purge(self.admin, self.project, graphic['id'],
            dict(operation_id=uuid4().hex, expected_revision=archived['graphic']['revision'], confirm=True))
        self.assertEqual(self.detail(task_id)['graphic_links'], [])
        self.assertEqual(self.runtime.tasks.list_attachments(self.member, self.project, task_id)['graphic_links'], [])
        for representation in ('thumbnail', 'preview', 'download'):
            with self.assertRaises(EditError):
                self.graphics.image(self.member, self.project, graphic['id'], created['version']['id'], representation)
        self.assertEqual(self.counts(), (0, 0, 1))

    def test_task_reference_cannot_be_projected_or_fetched_in_another_project(self):
        created = self.asset()
        task_id = self.task(created['graphic'])
        other = self.runtime.projects.create(1, dict(folder='OtherGraphics', name='Other'))['id']
        fixture.set_project_features('OtherGraphics', allow_graphics=True)
        with self.runtime.tasks.work() as work:
            self.assertEqual(work.tasks.graphic_links(other, task_id, 1), [])
        with self.assertRaises(EditError):
            self.runtime.tasks.read(self.admin, other, task_id)
        with self.assertRaises(EditError):
            self.graphics.image(self.admin, other, created['graphic']['id'], created['version']['id'])

    def test_mixed_archive_streams_referenced_bytes_and_uploaded_files_without_copying_storage(self):
        created = self.asset()
        task_id = self.task(created['graphic'], created['version']['id'])
        self.runtime.tasks.upload_attachment(self.admin, self.project, task_id,
            uuid4().hex, BytesIO(png('green')), 'menu.png')
        before = self.counts()
        archive, name = self.runtime.tasks.read_attachment_archive(self.member, self.project, task_id)
        self.addCleanup(archive.close)
        self.assertEqual(name, f'task_{task_id}_attachments.zip')
        with ZipFile(archive) as bundle:
            self.assertEqual(bundle.namelist(), ['menu.png', 'menu (2).png'])
            self.assertEqual(bundle.read('menu.png'), png('green'))
            self.assertEqual(bundle.read('menu (2).png'), png())
            self.assertIsNone(bundle.testzip())
        self.assertEqual(self.counts(), before)
        fixture.set_project_features('Fixture', allow_graphics=False)
        hidden, _ = self.runtime.tasks.read_attachment_archive(self.member, self.project, task_id)
        self.addCleanup(hidden.close)
        with ZipFile(hidden) as bundle:
            self.assertEqual(bundle.namelist(), ['menu.png'])

    def test_graphic_archive_obeys_graphics_size_limit_and_not_smaller_task_upload_limit(self):
        content = png() + b'\0' * (9 * 1024 * 1024)
        created = self.graphics.import_asset(self.admin, self.project,
            dict(operation_id=uuid4().hex, name='Large'), BytesIO(content), 'large.png')
        task_id = self.task(created['graphic'])
        before = self.counts()
        archive, _ = self.runtime.tasks.read_attachment_archive(self.member, self.project, task_id)
        self.addCleanup(archive.close)
        with ZipFile(archive) as bundle:
            self.assertEqual(bundle.read('large.png'), content)
        self.assertEqual(self.counts(), before)
        for name in ('MAX_TASK_GRAPHIC_ARCHIVE_FILES', 'MAX_TASK_GRAPHIC_ARCHIVE_BYTES'):
            with patch('scriptneko.services.tasks.' + name, 0), self.assertRaises(EditError) as caught:
                self.runtime.tasks.read_attachment_archive(self.member, self.project, task_id)
            self.assertEqual(caught.exception.code, 'too_large')

    def test_archive_rechecks_disabled_purged_changed_source_and_revoked_access_before_delivery(self):
        builder = self.runtime.tasks.archives.build
        for action in ('disable', 'purge', 'source', 'revoke'):
            fixture.set_project_features('Fixture', allow_graphics=True)
            created = self.asset()
            graphic = created['graphic']
            task_id = self.task(graphic)
            captured = []
            def changed(*args, **kwargs):
                archive = builder(*args, **kwargs)
                captured.append(archive)
                if action == 'disable':
                    fixture.set_project_features('Fixture', allow_graphics=False)
                elif action == 'revoke':
                    self.runtime.projects.assign(1, self.project, 2, remove=True)
                elif action == 'source':
                    self.graphics.upload_version(self.admin, self.project, graphic['id'],
                        dict(operation_id=uuid4().hex, expected_revision=graphic['revision'], kind='source'),
                        BytesIO(png('green')), 'changed.png')
                else:
                    archived = self.graphics.archive(self.admin, self.project, graphic['id'],
                        dict(operation_id=uuid4().hex, expected_revision=graphic['revision'], archived=True))
                    self.graphics.purge(self.admin, self.project, graphic['id'],
                        dict(operation_id=uuid4().hex, expected_revision=archived['graphic']['revision'], confirm=True))
                return archive
            with patch.object(self.runtime.tasks.archives, 'build', side_effect=changed), self.assertRaises(EditError) as caught:
                self.runtime.tasks.read_attachment_archive(self.member, self.project, task_id)
            self.assertEqual(caught.exception.code, 'forbidden' if action == 'revoke' else 'conflict')
            self.assertTrue(captured[0].closed)

    def test_existing_task_link_emits_once_after_commit_and_receipt_replay_is_silent(self):
        created = self.asset()
        saved = self.runtime.tasks.mutate(self.admin, self.project, 'create',
            dict(command_version=2, operation_id=uuid4().hex, title='Existing task'))
        task_id = saved['task_id']
        command = dict(operation_id=uuid4().hex, task_id=task_id, version_id=created['version']['id'])
        events = []
        def emitted(project_id, event, values):
            with fixture.data().connection() as conn:
                visible = conn.execute('SELECT count(*) FROM task_graphic_links WHERE task_id=? AND graphic_id=?',
                    (values['task_id'], created['graphic']['id'])).fetchone()[0]
            events.append((project_id, event, values['task_id'], visible))
        with patch.object(self.runtime.tasks, 'publish', side_effect=emitted):
            linked = self.graphics.task(self.admin, self.project, created['graphic']['id'], command)
            self.assertEqual(self.graphics.task(self.admin, self.project, created['graphic']['id'], command), linked)
            self.assertEqual(events, [(self.project, 'task_updated', task_id, 1)])
            new_command = dict(operation_id=uuid4().hex, task=dict(title='New linked task'))
            new = self.graphics.task(self.admin, self.project, created['graphic']['id'], new_command)
            self.assertEqual(self.graphics.task(self.admin, self.project, created['graphic']['id'], new_command), new)
        self.assertEqual(events, [(self.project, 'task_updated', task_id, 1),
                                 (self.project, 'task_created', new['link']['task_id'], 1)])
