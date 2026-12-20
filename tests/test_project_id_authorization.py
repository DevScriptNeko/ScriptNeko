"""K07a ACL identity across callers and still folder-backed resources."""

import test_plugin_app as fixture
from scriptneko.adapters.persistence.chat import ChatRepository
from scriptneko.adapters.persistence.dialogue_discussion import DiscussionRepository
from scriptneko.adapters.persistence.edits import EditsRepository, effective_roles
from scriptneko.adapters.persistence.file_workflow import FileWorkflowRepository
from scriptneko.adapters.persistence.notifications import NotificationsRepository
from scriptneko.adapters.persistence.project_exports import ExportRepository
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.services.edits import Actor, EditError


class ProjectIdAuthorizationTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.project = fixture.project_id()
        # The exact folder of B equals the authoritative ID of A. A folder must
        # never be passed to an ACL method or accepted as an alternate ID.
        self.alias = self.runtime.projects.create(
            1, {'folder': self.project, 'name': 'Collision', 'templates': []}
        )['id']
        self.actor = Actor(2)
        self.member = self.runtime.app.test_client()
        fixture.authenticate(self.member, admin=False)
        with self.member.session_transaction() as session:
            self.credentials = dict(session)
        self.grant(self.project)

    def grant(self, identity):
        with self.runtime.project_work(write=True) as work:
            work.projects.grant(identity, 2, 1)
            work.commit()

    def revoke(self, identity):
        with self.runtime.project_work(write=True) as work:
            work.projects.revoke(identity, 2)
            work.commit()

    def assert_forbidden(self, callback, code='forbidden'):
        with self.assertRaises(EditError) as error:
            callback()
        self.assertEqual(error.exception.code, code)

    def test_authority_and_recipient_queries_use_only_the_requested_project_id(self):
        with self.runtime.project_work() as work:
            conn = work.connection
            edits = EditsRepository(conn)
            edits.authorize(self.actor, self.project, 'editor')
            self.assert_forbidden(lambda: edits.authorize(self.actor, self.alias, 'editor'))
            self.assert_forbidden(lambda: ExportRepository(conn).authorize(
                self.actor, work.projects.get(self.alias), 'output'))
            queries = (
                lambda identity: [u['id'] for u in ChatRepository(conn).contacts(identity)],
                lambda identity: [u['id'] for u in DiscussionRepository(conn).recipients(identity)],
                lambda identity: [u['id'] for u in FileWorkflowRepository(conn).members(identity)],
            )
            for query in queries:
                self.assertIn(2, query(self.project))
                self.assertNotIn(2, query(self.alias))
            tasks = TasksRepository(conn)
            self.assertTrue(tasks.can_assign(self.project, 2))
            self.assertFalse(tasks.can_assign(self.alias, 2))
        self.grant(self.alias)
        self.revoke(self.project)
        with self.runtime.project_work() as work:
            edits = EditsRepository(work.connection)
            self.assert_forbidden(lambda: edits.authorize(self.actor, self.project, 'review'))
            edits.authorize(self.actor, self.alias, 'review')
            ExportRepository(work.connection).authorize(self.actor, work.projects.get(self.alias), 'output')
            self.assertFalse(TasksRepository(work.connection).can_assign(self.project, 2))
            self.assertTrue(TasksRepository(work.connection).can_assign(self.alias, 2))

    def test_effective_roles_and_workflow_assignments_do_not_cross_project_ids(self):
        self.grant(self.alias)
        with self.runtime.project_work(write=True) as work:
            work.projects.set_roles(self.project, 2, ['editor'])
            work.projects.set_roles(self.alias, 2, ['translator'])
            work.connection.execute('DELETE FROM translator_user_roles WHERE user_id=2')
            work.connection.execute("INSERT INTO translator_user_roles(user_id,role) VALUES (2,'proofreader')")
            work.commit()
        with self.runtime.project_work() as work:
            conn = work.connection
            self.assertEqual(effective_roles(conn, 2, self.project), ['editor'])
            self.assertEqual(effective_roles(conn, 2, self.alias), ['translator'])
            self.assertEqual(EditsRepository(conn).authorize(self.actor, self.project, 'review')['max_status'], 3)
            self.assertEqual(EditsRepository(conn).authorize(self.actor, self.alias, 'review')['max_status'], 1)
            workflow = FileWorkflowRepository(conn)
            self.assertEqual(workflow.members(self.project)[0]['effective_roles'], ['editor'])
            self.assertEqual(workflow.members(self.alias)[0]['effective_roles'], ['translator'])
        with self.runtime.project_work(write=True) as work:
            work.projects.set_roles(self.alias, 2, [])
            work.commit()
        with self.runtime.project_work() as work:
            self.assertEqual(effective_roles(work.connection, 2, self.alias), ['proofreader'])
            self.assertEqual(FileWorkflowRepository(work.connection).members(self.alias)[0]['effective_roles'], ['proofreader'])

    def test_notifications_and_groups_use_ids_even_when_a_folder_matches_an_id(self):
        from fixture_data import context_snapshot
        with self.runtime.project_work(write=True) as work:
            conn = work.connection
            conn.executemany('''INSERT INTO translator_editor_notifications
                (user_id,project_id,target_kind,context_snapshot,message) VALUES (2,?,'none',?,?)''',
                [(pid, context_snapshot(conn, pid, notification=True), message)
                 for pid, message in ((self.project, 'A'), (self.alias, 'B'))])
            chat = ChatRepository(conn)
            groups = []
            for pid in (self.project, self.alias):
                group = chat.save_group(pid, 1, None, pid, [1, 2])
                chat.send('group', group['id'], 1, pid)
                groups.append(group['id'])
            work.commit()
        user = {'id': 2, 'role': 'translator'}
        for identity, expected in ((self.project, 'A'), (self.alias, 'B')):
            with self.subTest(identity=identity):
                with self.runtime.project_work() as work:
                    notifications = NotificationsRepository(work.connection)
                    self.assertEqual(notifications.projects(user), [identity])
                    summary = notifications.summary(user)
                    rows, has_more = notifications.latest(user, through_id=summary['through_id'])
                    self.assertEqual([n['message'] for n in rows], [expected])
                    self.assertFalse(has_more)
                    self.assertEqual(summary['unread'], 1)
                    chat = ChatRepository(work.connection)
                    self.assertEqual(chat.unread(2), 1)
                    for project, group in zip((self.project, self.alias), groups):
                        self.assertEqual(chat.delivery(project, 2, 'chat_group_message', {'group_id': group}),
                                         project == identity)
                self.grant(self.alias)
                self.revoke(self.project)
        self.revoke(self.alias)
        with self.runtime.project_work() as work:
            notifications = NotificationsRepository(work.connection)
            summary = notifications.summary(user)
            self.assertEqual(notifications.latest(user, through_id=summary['through_id']), ([], False))
            self.assertEqual(summary['unread'], 0)
            self.assertEqual(ChatRepository(work.connection).unread(2), 0)

    def test_device_presence_guest_statistics_plugin_and_overlay_gates_resolve_current_id(self):
        token = self.runtime.device_credentials.issue(2, self.project, 'native')
        policy = self.runtime.presence.policy
        self.assertEqual(policy.project(self.credentials, self.project, guests=False)['project_id'], self.project)
        self.assert_forbidden(lambda: policy.project(self.credentials, self.alias, guests=False))
        self.assert_forbidden(lambda: self.runtime.device_credentials.issue(2, self.alias, 'native'))
        self.assert_forbidden(lambda: self.runtime.device_connections.project(self.actor, self.alias))
        self.assert_forbidden(lambda: self.runtime.overlay_windows.owner(self.actor, self.alias), 'role_forbidden')
        self.assert_forbidden(lambda: self.runtime.statistics.read(self.actor, self.alias, 'page'))
        self.assertEqual(self.runtime.guest_entry.page(self.project, 2, '')['destination'], 'editor')
        self.assertEqual(self.runtime.guest_entry.page(self.alias, 2, '')['destination'], 'login')
        self.assertEqual(self.member.get('/editor/Fixture/').status_code, 200)
        self.assertEqual(self.member.get(f'/editor/{self.project}/').status_code, 403)
        self.runtime.config.update({'PLUGINS': {'example_quality': {'enabled': True}}})
        def inspect(identity):
            return self.member.post(f'/api/v1/projects/{identity}/plugins/example_quality/actions/inspect',
                                    json={'payload': {'text': '[tag]'}})
        self.assertEqual(inspect(self.project).status_code, 200)
        self.assertEqual(inspect(self.alias).status_code, 403)
        self.grant(self.alias)
        self.revoke(self.project)
        self.assertIsNone(self.runtime.device_credentials.validate(token, self.project, 'native'))
        self.assert_forbidden(lambda: policy.project(self.credentials, self.project, guests=False))
        self.assertEqual(policy.project(self.credentials, self.alias, guests=False)['project_id'], self.alias)
        fresh = self.runtime.device_credentials.issue(2, self.alias, 'native')
        self.assertEqual(self.runtime.device_credentials.validate(fresh, self.alias, 'native')['id'], 2)
        self.assertEqual(self.runtime.device_connections.project(self.actor, self.alias).id, self.alias)
        self.assertEqual(self.runtime.overlay_windows.owner(self.actor, self.alias)[2], self.alias)
        self.assertEqual(self.runtime.statistics.read(self.actor, self.alias, 'page')['project_id'], self.alias)
        self.assertEqual(self.runtime.guest_entry.page(self.alias, 2, '')['destination'], 'editor')
        self.assertEqual(self.member.get('/editor/Fixture/').status_code, 403)
        self.assertEqual(self.member.get(f'/editor/{self.project}/').status_code, 200)
        self.assertEqual(inspect(self.project).status_code, 403)
        self.assertEqual(inspect(self.alias).status_code, 200)
