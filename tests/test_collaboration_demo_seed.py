"""The explicit demo is offline, narrow, recoverable and does not duplicate data."""

import json
from unittest.mock import patch

from fixture_data import insert_task
import test_plugin_app as fixture
from scriptneko.adapters.persistence.sqlite import connect
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.bootstrap.locking import DataDirectoryBusy
from scriptneko.services.edits import Actor
from tools.seed_collaboration_demo import seed_demo


class CollaborationDemoSeedTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.root = self.runtime.paths.root
        self.database = self.runtime.paths.database
        self.project = fixture.project_id()
        with fixture.data().connection() as connection:
            self.task_id = insert_task(connection, self.project, title="Original task", created_by=1, body="Keep this body").lastrowid

    def run_seed(self, apply=False):
        return seed_demo(self.root, self.project, "fixture-admin", apply=apply)

    def read_counts(self):
        with connect(self.database) as connection:
            return tuple(connection.execute(
                "SELECT (SELECT COUNT(*) FROM translator_users),(SELECT COUNT(*) FROM translator_chat_messages),(SELECT COUNT(*) FROM translator_editor_notifications),(SELECT COUNT(*) FROM translator_task_comments)"
            ).fetchone())

    def test_preview_is_read_only_and_running_server_blocks_apply(self):
        before = self.read_counts()
        result = self.run_seed()
        self.assertFalse(result["applied"])
        self.assertEqual(result["notifications"]["planned"], 100)
        self.assertEqual([row["action"] for row in result["accounts"]], ["create"] * 3)
        self.assertEqual(before, self.read_counts())
        self.assertFalse(list(self.root.glob("demo-collaboration-*")))
        with self.assertRaises(DataDirectoryBusy):
            self.run_seed(apply=True)
        self.assertEqual(before, self.read_counts())

    def test_apply_and_replay_create_three_scoped_contacts_messages_and_exactly_100_notifications(self):
        self.runtime.close()
        first = self.run_seed(apply=True)
        again = self.run_seed(apply=True)
        self.assertEqual((first["notifications_inserted"], again["notifications_inserted"]), (100, 0))
        self.assertEqual(first["chat_message_ids"], again["chat_message_ids"])
        self.assertEqual(self.read_counts(), (5, 3, 100, 0))
        self.assertEqual(again["notifications"]["current_unread"], 100)
        contacts = self.runtime.chat.contacts(Actor(1), self.project)["users"]
        self.assertEqual({row["username"]: row["unread"] for row in contacts if row["username"].startswith("demo_")},
                         {"demo_aya": 1, "demo_ren": 1, "demo_mika": 1})
        feed = self.runtime.notifications.read(1)
        self.assertEqual((feed["unread"], len(feed["notifications"])), (100, 10))
        notifications = list(feed["notifications"])
        while feed["next_cursor"] is not None:
            feed = self.runtime.notifications.read(1, cursor=feed["next_cursor"])
            self.assertLessEqual(len(feed["notifications"]), 10)
            notifications.extend(feed["notifications"])
        self.assertEqual(len(notifications), 100)
        self.assertEqual(len({row["id"] for row in notifications}), 100)
        self.assertTrue(all(row["target_available"] and row["task_id"] == self.task_id for row in notifications))
        with connect(self.database) as connection:
            accounts = list(connection.execute("SELECT id,username,role FROM translator_users WHERE username LIKE 'demo_%' ORDER BY id"))
            self.assertEqual([row["role"] for row in accounts], ["translator"] * 3)
            self.assertEqual(set(first["chat_message_ids"]), {row["username"] for row in accounts})
            for row in accounts:
                self.assertEqual(list(connection.execute("SELECT project_id FROM translator_project_access WHERE user_id=?", (row["id"],)))[0][0], self.project)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM translator_user_project_roles WHERE user_id=?", (row["id"],)).fetchone()[0], 0)
            self.assertTrue(all(row[0].startswith("[WIADOMOŚĆ TESTOWA]") for row in connection.execute("SELECT body FROM translator_chat_messages")))
            notifications = list(connection.execute("SELECT user_id,target_kind,task_id,message FROM translator_editor_notifications"))
            self.assertTrue(all(row["user_id"] == 1 and row["target_kind"] == "task" and row["task_id"] == self.task_id for row in notifications))
            self.assertTrue(all("[DEMO " in row["message"] for row in notifications))
            original = connection.execute("SELECT title,body,revision FROM translator_tasks WHERE id=?", (self.task_id,)).fetchone()
            self.assertEqual(tuple(original), ("Original task", "Keep this body", 0))
        manifest = json.loads((self.root / ("demo-collaboration-" + first["batch"] + ".json")).read_text(encoding="utf-8"))
        self.assertEqual(len(manifest["notification_ids"]), 100)
        self.assertNotIn("password", json.dumps(manifest).lower())

    def test_notification_phase_rolls_back_then_recovers_without_duplicate_messages(self):
        self.runtime.close()
        original = TasksRepository.notify_mention
        count = 0

        def interrupted(repo, *args):
            nonlocal count
            count += 1
            if count == 48:
                raise RuntimeError("Synthetic interruption")
            return original(repo, *args)

        with patch.object(TasksRepository, "notify_mention", interrupted):
            with self.assertRaisesRegex(RuntimeError, "Synthetic interruption"):
                self.run_seed(apply=True)
        self.assertEqual(self.read_counts(), (5, 3, 0, 0))
        result = self.run_seed(apply=True)
        self.assertEqual(result["notifications_inserted"], 100)
        self.assertEqual(self.read_counts(), (5, 3, 100, 0))

    def test_reserved_existing_account_is_never_reused_without_manifest(self):
        fixture.data().user("demo_aya", "fixture-only-demo-password", "translator", created_by=1)
        before = self.read_counts()
        with self.assertRaisesRegex(ValueError, "Reserved demo username already exists"):
            self.run_seed()
        self.runtime.close()
        with self.assertRaisesRegex(ValueError, "Reserved demo username already exists"):
            self.run_seed(apply=True)
        self.assertEqual(self.read_counts(), before)
        self.assertFalse(list(self.root.glob("demo-collaboration-*")))
