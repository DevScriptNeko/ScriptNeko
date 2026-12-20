"""K07c resource identity, deliberate registration, historical receipts and scope."""
import sqlite3
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.adapters.persistence.file_groups import FileGroupsRepository
from scriptneko.adapters.persistence.file_workflow import FileWorkflowRepository
from scriptneko.services.edits import Actor, EditError


def operation(**values):
    return dict(operation_id=uuid4().hex, **values)


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = fixture.application.app
        self.app.config['SCRIPTNEKO_PROFILE'] = self.profile
        self.admin = self.app.test_client()
        self.member = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = fixture.project_id()
        fixture.data().grant(2, 'Fixture', 1)
        self.other = self.runtime.projects.create(1, {'folder': 'Other', 'name': 'Other'})['id']
        self.base = f'/api/v1/projects/{self.project}'
        self.groups = self.base + '/file-groups'

    def create(self, keys, name='Collection'):
        body = operation(name=name, file_keys=keys)
        response = self.admin.post(self.groups, json=body)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json['group'], body

    def documents(self):
        with fixture.data().connection() as conn:
            return [tuple(row) for row in conn.execute(
                'SELECT id,project_id,file_key FROM documents ORDER BY id')]

    def test_group_registration_order_and_current_projection_follow_document_ids(self):
        first = fixture.data().document('Fixture', 'known.json')[1]
        group, body = self.create(['missing/nested.json', 'known.json', 'missing/nested.json'])
        self.assertEqual(group['file_keys'], ['missing/nested.json', 'known.json'])
        with fixture.data().connection() as conn:
            members = [tuple(row) for row in conn.execute('''SELECT m.position,m.document_id,d.file_key
                FROM translator_editor_file_group_members m JOIN documents d ON d.id=m.document_id
                WHERE m.group_id=? ORDER BY m.position''', (group['id'],))]
            self.assertEqual([(row[0], row[2]) for row in members], [(0, 'missing/nested.json'), (1, 'known.json')])
            self.assertEqual(members[1][1], first)
            receipt = conn.execute('SELECT fingerprint,result FROM file_group_operations WHERE operation_id=?',
                                   (body['operation_id'],)).fetchone()
            receipt = tuple(receipt)
            # A synthetic location change proves metadata follows identity, not spelling.
            conn.execute('UPDATE documents SET file_key=? WHERE id=?', ('new-location.json', first))
            # V28 can retain historical duplicate positions even though new requests deduplicate.
            conn.execute('INSERT INTO translator_editor_file_group_members(group_id,position,document_id) VALUES (?,2,?)',
                         (group['id'], first))
        current = self.admin.get(self.groups).json['groups'][0]
        self.assertEqual(current['file_keys'], ['missing/nested.json', 'new-location.json', 'new-location.json'])
        replay = self.admin.post(self.groups, json=body)
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json['group'], group)
        with fixture.data().connection() as conn:
            self.assertEqual(tuple(conn.execute(
                'SELECT fingerprint,result FROM file_group_operations WHERE operation_id=?',
                (body['operation_id'],)).fetchone()), receipt)
        self.assertFalse((self.runtime.paths.projects / 'Fixture/missing/nested.json').exists())

    def test_new_case_unicode_and_portable_path_collisions_rollback_registration(self):
        self.create(['Known.json', 'café.json'])
        before = self.documents()
        for keys, expected in [
            (['fresh.json', 'known.json'], 409),
            (['fresh.json', 'cafe\u0301.json'], 409),
            (['new.json', 'NEW.json'], 409),
            (['fresh.json', 'CON.json'], 400),
            (['fresh.json', 'illegal?.json'], 400),
            (['fresh.json', 'trailing.'], 400),
        ]:
            with self.subTest(keys=keys):
                body = operation(name='Rejected', file_keys=keys)
                response = self.admin.post(self.groups, json=body)
                self.assertEqual(response.status_code, expected, response.json)
                self.assertEqual(self.documents(), before)
                with fixture.data().connection() as conn:
                    self.assertIsNone(conn.execute('SELECT 1 FROM file_group_operations WHERE operation_id=?',
                                                   (body['operation_id'],)).fetchone())
        accepted, _ = self.create(['Known.json', 'café.json'], 'Exact names')
        self.assertEqual(accepted['file_keys'], ['Known.json', 'café.json'])
        self.assertEqual(self.documents(), before)

    def test_read_keeps_missing_empty_documents_and_scopes_workflow_metadata(self):
        identity = fixture.data().document('Fixture', 'missing.json')[1]
        untouched = fixture.data().document('Fixture', 'empty.json')[1]
        foreign = fixture.data().document('Other', 'missing.json')[1]
        with fixture.data().connection() as conn:
            conn.execute("INSERT INTO translator_editor_file_status(document_id,status,pipeline_status) VALUES (?,'complete','approved')", (foreign,))
            conn.execute('INSERT INTO translator_file_assignments(document_id,user_id,assigned_by) VALUES (?,2,1)', (foreign,))
            before = list(conn.iterdump())
        rows = self.member.get(self.base + '/files')
        self.assertEqual(rows.status_code, 200, rows.json)
        rows = {row['file_key']: row for row in rows.json['files']}
        self.assertEqual(rows['missing.json']['document_id'], identity)
        self.assertEqual(rows['empty.json']['document_id'], untouched)
        self.assertTrue(rows['missing.json']['missing'])
        self.assertFalse(rows['missing.json']['synced'])
        self.assertEqual(rows['missing.json']['entry_count'], 0)
        self.assertEqual(rows['missing.json']['pipeline_status'], 'untranslated')
        self.assertIsNone(rows['missing.json']['assigned_to'])
        for path in [f'/documents/{identity}/entries', f'/documents/{identity}/workflow', '/file-groups']:
            self.assertEqual(self.member.get(self.base + path).status_code, 200)
        self.assertEqual(self.member.get(self.base + f'/documents/{identity}/entries').json['dialogues'], [])
        page = self.member.get(self.base + '/statistics/page').json
        self.assertEqual(page['project']['total_files'], 0)
        self.assertEqual(page['project']['completed_files'], 0)
        with fixture.data().connection() as conn:
            self.assertEqual(list(conn.iterdump()), before)

    def test_workflow_status_assignment_follow_document_and_keep_history_on_replay(self):
        identity = fixture.data().document('Fixture', 'missing.json')[1]
        url = self.base + f'/documents/{identity}/workflow'
        assigned = self.admin.patch(url, json=operation(user_id=2, revision=0))
        self.assertEqual(assigned.status_code, 200, assigned.json)
        status = operation(status='approved', revision=1)
        saved = self.admin.patch(url, json=status)
        self.assertEqual(saved.status_code, 200, saved.json)
        with fixture.data().connection() as conn:
            provenance = tuple(conn.execute('SELECT user_id,assigned_by,assigned_at FROM translator_file_assignments WHERE document_id=?', (identity,)).fetchone())
            conn.execute('UPDATE documents SET file_key=? WHERE id=?', ('renamed.json', identity))
        current = self.admin.get(url).json['workflow']
        self.assertEqual(current['file_key'], 'renamed.json')
        self.assertEqual(current['pipeline_status'], 'approved')
        self.assertEqual(current['assigned_to']['user_id'], 2)
        with patch.object(FileWorkflowRepository, 'document', side_effect=AssertionError('replay must precede document lookup')):
            replay = self.runtime.file_workflow.update(Actor(1), self.project, identity, status)
        self.assertEqual(replay, saved.json)
        self.assertEqual(replay['workflow']['file_key'], 'missing.json')
        with fixture.data().connection() as conn:
            self.assertEqual(tuple(conn.execute('SELECT user_id,assigned_by,assigned_at FROM translator_file_assignments WHERE document_id=?', (identity,)).fetchone()), provenance)
        self.assertEqual(self.admin.get(url).json['workflow']['revision'], 2)

    def test_group_replay_survives_deleted_group_and_documents_without_registration(self):
        group, body = self.create(['missing.json'])
        update = operation(name='Changed', file_keys=['second.json'], revision=0)
        url = self.groups + f'/{group["id"]}'
        saved = self.admin.put(url, json=update)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(self.admin.delete(url, json=operation(revision=1)).status_code, 200)
        with fixture.data().connection() as conn:
            conn.execute('DELETE FROM documents WHERE project_id=?', (self.project,))
            before = list(conn.iterdump())
        with patch.object(FileGroupsRepository, 'get', side_effect=AssertionError('replay must precede group lookup')), patch.object(
            FileGroupsRepository, 'register_documents', side_effect=AssertionError('replay must not register documents')
        ):
            self.assertEqual(self.runtime.file_groups.mutate(Actor(1), self.project, 'create', body)['group'], group)
            self.assertEqual(self.runtime.file_groups.mutate(Actor(1), self.project, 'update', update, group['id']), saved.json)
        with fixture.data().connection() as conn:
            self.assertEqual(list(conn.iterdump()), before)

    def test_membership_rejects_cross_project_insert_update_and_parent_moves(self):
        group, _ = self.create(['first.json', 'second.json'])
        foreign = fixture.data().document('Other', 'first.json')[1]
        with fixture.data().connection() as conn:
            first = conn.execute('SELECT document_id FROM translator_editor_file_group_members WHERE group_id=? AND position=0', (group['id'],)).fetchone()[0]
            with self.assertRaises(EditError) as caught:
                FileGroupsRepository(conn).save(self.other, 'Wrong project', [], group_id=group['id'])
            self.assertEqual(caught.exception.code, 'not_found')
            attempts = [
                ('INSERT INTO translator_editor_file_group_members(group_id,position,document_id) VALUES (?,2,?)', (group['id'], foreign)),
                ('UPDATE translator_editor_file_group_members SET document_id=? WHERE group_id=? AND position=0', (foreign, group['id'])),
                ('UPDATE translator_editor_file_groups SET project_id=? WHERE id=?', (self.other, group['id'])),
                ('UPDATE documents SET project_id=? WHERE id=?', (self.other, first)),
                ('DELETE FROM documents WHERE id=?', (first,)),
            ]
            for statement, parameters in attempts:
                with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                    conn.execute(statement, parameters)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(self.admin.get(self.groups).json['groups'][0]['file_keys'], ['first.json', 'second.json'])


class LocalFileResourceIdentityTests(Scenarios, fixture.AppTestCase):
    profile = 'local'


class TeamFileResourceIdentityTests(Scenarios, fixture.AppTestCase):
    profile = 'team'
