"""Restrictive module settings on synthetic databases, never installation data."""

from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch
from uuid import uuid4

from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.module_access import ModuleAccessWork
from scriptneko.adapters.persistence.projects import ProjectsRepository
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.domain.module_access import (
    MODULES, PROJECT_MODULES, decode_modules, effective_modules, module_allowed,
    require_module,
)
from scriptneko.services.edits import EditError
from scriptneko.services.module_access import ModuleAccess


class ModuleAccessTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / 'synthetic.db'
        migrate(self.path, migrations=MIGRATIONS[:63])
        self.pid = 'a' * 32
        with connect(self.path) as conn:
            conn.execute('''INSERT INTO translator_users(id,username,password_hash,role,is_active)
                VALUES (1,'owner','fixture','admin',1),(2,'member','fixture','translator',1),
                    (3,'inactive','fixture','translator',0),(4,'outsider','fixture','translator',1)''')
            conn.execute('INSERT INTO projects(id,folder,storage_key,metadata) VALUES (?,?,?,?)',
                         (self.pid, 'Fixture', 'fixture', json.dumps(dict(templates=[], name='Fixture',
                             allow_graphics=True, allow_chat=True, private_custom={'keep': 12}))))
            conn.execute('INSERT INTO translator_project_access(user_id,project_id,granted_by) VALUES (2,?,1)', (self.pid,))
        migrate(self.path)
        self.service = ModuleAccess(partial(ModuleAccessWork, self.path))

    def state(self, kind='project', subject=None):
        return self.service.read(1, kind, self.pid if subject is None else subject)

    def command(self, kind='project', subject=None, **changes):
        state = self.state(kind, subject)
        return dict(operation_id=uuid4().hex, revision=state['revision'], modules=state['modules'] | changes)

    def allowed(self, uid, name):
        with connect(self.path) as conn:
            return module_allowed(conn, uid, self.pid, name)

    def test_migration_preserves_existing_membership_roles_ai_and_metadata(self):
        with connect(self.path) as conn:
            member = conn.execute('SELECT allow_ai_chat,ai_chat_daily_tokens FROM translator_project_access WHERE user_id=2').fetchone()
            self.assertEqual(member['allow_ai_chat'], 0)
            self.assertGreater(member['ai_chat_daily_tokens'], 0)
            self.assertEqual(json.loads(conn.execute('SELECT metadata FROM projects').fetchone()[0])['private_custom'], {'keep': 12})
            for table in ('account_module_access', 'project_module_access', 'module_access_operations'):
                self.assertEqual(conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0], 0)
            self.assertEqual(conn.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(migrate(self.path), 0)

    def test_pre_video_ceiling_keeps_old_rights_without_granting_new_ones(self):
        for names in (PROJECT_MODULES, MODULES):
            old = {key: key != 'tasks' for key in names if key != 'movies'}
            self.assertEqual(decode_modules(json.dumps(old), names), old | {'movies': False})
            old.pop('notes')
            self.assertIsNone(decode_modules(json.dumps(old), names))
        self.assertTrue(self.allowed(2, 'movies'))
        self.service.update(1, 'account', 2, self.command('account', 2, movies=False))
        self.assertFalse(self.allowed(2, 'movies'))
        self.assertTrue(self.allowed(1, 'movies'))
        self.service.update(1, 'project', self.pid, self.command(movies=False))
        self.assertFalse(self.allowed(1, 'movies'))

    def test_defaults_and_revision_js_safe(self):
        for kind, subject in (('project', self.pid), ('account', 2)):
            state = self.state(kind, subject)
            self.assertEqual(set(state['modules']), set(MODULES))
            self.assertTrue(all(state['modules'].values()))
            self.assertTrue(0 <= state['revision'] < 1 << 52)
        self.assertFalse(self.allowed(3, 'tasks'))
        self.assertFalse(self.allowed(99, 'tasks'))
        self.assertFalse(self.allowed(True, 'tasks'))

    def test_account_ceiling_and_project_switch_intersect(self):
        self.service.update(1, 'account', 2, self.command('account', 2, tasks=False, glossary=False))
        self.assertFalse(self.allowed(2, 'tasks'))
        self.assertTrue(self.allowed(2, 'dialogues'))
        self.service.update(1, 'project', self.pid, self.command(characters=False))
        self.assertFalse(self.allowed(2, 'characters'))
        self.assertFalse(self.allowed(1, 'characters'))
        self.assertTrue(self.allowed(2, 'chat'))

    def test_admin_ignores_account_cap_but_project_switch_applies(self):
        self.service.update(1, 'account', 1, self.command('account', 1, dialogues=False, notes=False))
        self.assertTrue(self.allowed(1, 'dialogues'))
        self.service.update(1, 'project', self.pid, self.command(dialogues=False))
        self.assertFalse(self.allowed(1, 'dialogues'))
        # Administration can always recover even when every feature is off.
        command = self.command()
        command['modules'] = dict.fromkeys(MODULES, False)
        self.service.update(1, 'project', self.pid, command)
        self.assertEqual(self.state()['modules'], dict.fromkeys(MODULES, False))

    def test_ceiling_never_creates_membership_role_or_ai_approval(self):
        self.assertTrue(self.allowed(4, 'tasks'))  # Caller still owes membership.
        self.service.update(1, 'account', 2, self.command('account', 2, ai_chat=True))
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT allow_ai_chat FROM translator_project_access WHERE user_id=2').fetchone()[0], 0)
            self.assertIsNone(conn.execute('SELECT 1 FROM translator_project_access WHERE user_id=4').fetchone())
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translator_user_project_roles').fetchone()[0], 0)

    def test_graphics_chat_have_single_authority_and_legacy_changes_conflict(self):
        old = self.command(tasks=False)
        with connect(self.path) as conn:
            ProjectsRepository(conn).patch(self.pid, dict(allow_graphics=False, allow_chat=False))
        self.assertFalse(self.allowed(1, 'graphics'))
        self.assertFalse(self.allowed(2, 'chat'))
        with self.assertRaises(EditError) as caught:
            self.service.update(1, 'project', self.pid, old)
        self.assertEqual(caught.exception.code, 'conflict')
        self.service.update(1, 'project', self.pid, self.command(graphics=True))
        with connect(self.path) as conn:
            metadata = json.loads(conn.execute('SELECT metadata FROM projects').fetchone()[0])
            self.assertTrue(metadata['allow_graphics'])
            self.assertFalse(metadata['allow_chat'])
            stored = json.loads(conn.execute('SELECT modules FROM project_module_access').fetchone()[0])
            self.assertEqual(set(stored), set(PROJECT_MODULES))
            self.assertEqual(metadata['private_custom'], {'keep': 12})

    def test_missing_legacy_flags_preserve_current_defaults(self):
        with connect(self.path) as conn:
            ProjectsRepository(conn).patch(self.pid, {}, remove=('allow_graphics', 'allow_chat'))
        self.assertFalse(self.allowed(1, 'graphics'))
        self.assertTrue(self.allowed(1, 'chat'))

    def test_current_admin_and_subject_rechecked_on_receipt_replay(self):
        command = self.command(tasks=False)
        result = self.service.update(1, 'project', self.pid, command)
        self.assertEqual(self.service.update(1, 'project', self.pid, command), result)
        with connect(self.path) as conn:
            conn.execute("UPDATE translator_users SET role='translator' WHERE id=1")
        with self.assertRaises(EditError) as caught:
            self.service.update(1, 'project', self.pid, command)
        self.assertEqual(caught.exception.code, 'forbidden')
        with connect(self.path) as conn:
            conn.execute("UPDATE translator_users SET role='admin' WHERE id=1")
            conn.execute('UPDATE projects SET metadata=NULL WHERE id=?', (self.pid,))
        with self.assertRaises(EditError) as caught:
            self.service.update(1, 'project', self.pid, command)
        self.assertEqual(caught.exception.code, 'not_found')

    def test_operation_id_binds_subject_revision_and_modules(self):
        command = self.command(tasks=False)
        self.service.update(1, 'project', self.pid, command)
        altered = command | dict(modules=command['modules'] | dict(tasks=True))
        with self.assertRaises(EditError) as caught:
            self.service.update(1, 'project', self.pid, altered)
        self.assertEqual(caught.exception.code, 'operation_conflict')

    def test_invalid_commands_are_atomic_and_fail_closed(self):
        before = self.state()
        command = self.command(tasks=False)
        invalid = [None, [], command | {'extra': True}, command | {'revision': True},
                   command | {'revision': 1 << 52}, command | {'operation_id': '../x'},
                   command | {'modules': command['modules'] | {'tasks': 0}},
                   command | {'modules': {'tasks': False}},
                   command | {'modules': command['modules'] | {'unknown': True}}]
        for body in invalid:
            with self.subTest(body=body), self.assertRaises(EditError) as caught:
                self.service.update(1, 'project', self.pid, body)
            self.assertEqual(caught.exception.code, 'invalid')
            self.assertEqual(self.state(), before)

    def test_failed_project_patch_rolls_back_policy_and_receipt(self):
        before = self.state()
        with patch.object(ProjectsRepository, 'patch', side_effect=RuntimeError('synthetic failure')):
            with self.assertRaises(RuntimeError):
                self.service.update(1, 'project', self.pid, self.command(chat=False, tasks=False))
        self.assertEqual(self.state(), before)
        with connect(self.path) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM module_access_operations').fetchone()[0], 0)

    def test_concurrent_updates_have_one_winner(self):
        one, two = self.command(tasks=False), self.command(glossary=False)
        barrier = Barrier(2)
        def save(body):
            barrier.wait(5)
            try:
                return self.service.update(1, 'project', self.pid, body)
            except EditError as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(save, [one, two]))
        self.assertEqual(results.count('conflict'), 1)

    def test_malformed_stored_policy_denies_modules_and_unknown_names(self):
        with connect(self.path) as conn:
            conn.execute('INSERT INTO account_module_access VALUES (2,1,?)', (json.dumps({'tasks': True}),))
            self.assertFalse(any(effective_modules(conn, 2, self.pid).values()))
            self.assertFalse(module_allowed(conn, 1, self.pid, 'made_up'))
            with self.assertRaises(EditError):
                require_module(conn, 2, self.pid, 'tasks')
            self.assertIsNone(decode_modules('{"tasks":true,"tasks":false}'))
        self.service.update(1, 'project', self.pid, self.command(notes=False))
        with connect(self.path) as conn:
            conn.execute("UPDATE project_module_access SET modules='{}'")
            self.assertFalse(any(effective_modules(conn, 1, self.pid).values()))

    def test_member_and_anonymous_cannot_manage_any_settings(self):
        for uid in (None, 2, 3, True, 999):
            with self.subTest(uid=uid), self.assertRaises(EditError) as caught:
                self.service.read(uid, 'account', 2)
            self.assertEqual(caught.exception.code, 'forbidden')


if __name__ == '__main__':
    unittest.main()
