from scriptneko.services.guest_entry import guest_grant_key
"""Bounded task reads and durable reader isolation on real local/team databases."""

import sqlite3
import time
from unittest.mock import patch

import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures
from fixture_data import insert_task
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.services.edits import Actor, EditError


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create

    def test_counts_and_records_share_snapshot_during_concurrent_write(self):
        ids = self.seed(3)
        original = TasksRepository.counts

        def interleave(repo, project, actor):
            result = original(repo, project, actor)
            # A separate real connection commits between the aggregate and page SELECT.
            with fixture.data().connection() as conn:
                insert_task(conn, self.project, title='Concurrent', assign_everyone=1)
                conn.execute(
                    "INSERT INTO task_reads(actor_key,task_id) VALUES (?,?)",
                    (actor.key, ids[0]),
                )
            return result

        with patch.object(TasksRepository, "counts", interleave):
            page = self.admin.get(self.base + "?status=unread").json
        self.assertEqual(
            (
                page["total"],
                len(page["tasks"]),
                page["counts"]["total"],
                page["counts"]["relevant_unread"],
            ),
            (3, 3, 3, 3),
        )
        self.assertEqual([row["id"] for row in page["tasks"]], ids)
        refreshed = self.admin.get(self.base + "?status=unread").json
        self.assertEqual((refreshed["total"], refreshed["counts"]["total"]), (3, 4))
        self.assertNotIn(ids[0], [row["id"] for row in refreshed["tasks"]])

    def seed(self, count=205):
        with fixture.data().connection() as conn:
            for i in range(count):
                insert_task(conn, self.project, created_by=1, title=f'Task {i}',
                            body='Straße literal %_' if i == 0 else 'x' * 20000,
                            status=('todo', 'in_progress', 'resolved')[i % 3],
                            category='typo' if i % 2 else 'code', assign_everyone=1,
                            created_at='2026-09-30 00:00:00')
            return [
                row[0]
                for row in conn.execute(
                    "SELECT id FROM translator_tasks ORDER BY (status='resolved'),created_at DESC,id DESC"
                )
            ]

    def test_pages_are_bounded_stable_and_counts_are_global(self):
        ids = self.seed()
        default = self.admin.get(self.base).json
        self.assertEqual((len(default["tasks"]), default["total"]), (50, 205))
        received = []
        for offset in (0, 100, 200):
            response = self.admin.get(
                self.base, query_string={"limit": 100, "offset": offset}
            )
            self.assertEqual(response.status_code, 200, response.json)
            page = response.json
            self.assertEqual(
                page["counts"],
                {"total": 205, "open_count": 137, "relevant_unread": 205,
                 "todo_count": 69, "in_progress_count": 68, "resolved_count": 68, "average_progress": 0},
            )
            self.assertLess(len(response.data), 100000)
            self.assertTrue(
                all(
                    "body" not in row
                    and "project_folder" not in row
                    and not row["is_seen"]
                    for row in page["tasks"]
                )
            )
            received.extend(row["id"] for row in page["tasks"])
        self.assertEqual(received, ids)
        self.assertEqual(
            self.admin.get(self.base + "?limit=100&offset=999999").json["offset"], 200
        )
        filtered = self.admin.get(
            self.base + "?status=resolved&category=typo&limit=10"
        ).json
        self.assertEqual(filtered["total"], 34)
        self.assertEqual(filtered["counts"], default["counts"])
        literal = self.admin.get(
            self.base, query_string={"q": "STRASSE LITERAL %_"}
        ).json
        self.assertEqual([row["title"] for row in literal["tasks"]], ["Task 0"])
        empty = self.admin.get(self.base + "?q=absent&offset=20").json
        self.assertEqual((empty["tasks"], empty["total"], empty["offset"]), ([], 0, 0))
        self.assertEqual(empty["counts"], default["counts"])

    def test_query_and_read_payload_validation(self):
        for query in (
            "limit=0",
            "limit=101",
            "limit=1.0",
            "limit=-1",
            "offset=1000001",
            "offset=-1",
            "limit=2&limit=3",
            "extra=x",
            "status=bad",
            "category=bad",
            "q=" + "x" * 301,
            "entry_id=0", "entry_id=-1", "entry_id=1.0", "entry_id=",
            "entry_id=9223372036854775808", "entry_id=1&entry_id=2",
        ):
            self.assertEqual(
                self.admin.get(self.base + "?" + query).status_code, 400, query
            )

        self.check_read_payload_validation()

    def test_entry_filter_is_bounded_and_preserves_global_counts(self):
        ids = [self.create(title=f"Linked {i}").json["task_id"] for i in range(7)]
        self.create(title="Unlinked", entry_id=None)
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_tasks SET status='resolved',progress=100 WHERE id=?", (ids[0],))
        pages = [self.admin.get(self.base, query_string={"entry_id": self.entry["id"], "limit": 5, "offset": offset}).json for offset in (0, 5)]
        self.assertEqual([page["total"] for page in pages], [7, 7])
        self.assertEqual([len(page["tasks"]) for page in pages], [5, 2])
        self.assertEqual(set(ids), {row["id"] for page in pages for row in page["tasks"]})
        self.assertTrue(all(row["entry_id"] == self.entry["id"] for page in pages for row in page["tasks"]))
        self.assertTrue(all(page["counts"]["total"] == 8 for page in pages))
        resolved = self.admin.get(self.base, query_string={"entry_id": self.entry["id"], "status": "resolved"}).json
        self.assertEqual([row["id"] for row in resolved["tasks"]], [ids[0]])

    def test_entry_filter_never_crosses_projects_or_bypasses_access(self):
        self.create()
        other = self.runtime.projects.create(1, {"name": "Other", "folder": "Other"})["id"]
        response = self.admin.get(f"/api/v1/projects/{other}/tasks", query_string={"entry_id": self.entry["id"]})
        self.assertEqual((response.status_code, response.json["total"], response.json["tasks"]), (200, 0, []))
        self.assertEqual(self.admin.get(self.base + "?entry_id=9223372036854775807").json["total"], 0)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.get(self.base, query_string={"entry_id": self.entry["id"]}).status_code, 403)
        with fixture.data().connection() as conn:
            conn.execute("DELETE FROM translator_editor_entries WHERE id=?", (self.entry["id"],))
        self.assertEqual(self.admin.get(self.base, query_string={"entry_id": self.entry["id"]}).json["total"], 0)

    def check_read_payload_validation(self):
        for body in (
            None,
            [],
            {},
            {"task_ids": []},
            {"task_ids": [True]},
            {"task_ids": ["1"]},
            {"task_ids": [0]},
            {"task_ids": [2**63]},
            {"task_ids": [1] * 501},
            {"task_ids": [1], "actor_key": "user:2"},
        ):
            self.assertEqual(
                self.admin.put(self.base + "/read-state", json=body).status_code,
                400,
                body,
            )
        self.assertEqual(
            self.admin.put(
                self.base + "/read-state?q=x", json={"task_ids": [1]}
            ).status_code,
            400,
        )
        large = self.admin.put(
            self.base + "/read-state", data=" " * 32769, content_type="application/json"
        )
        self.assertEqual((large.status_code, large.json["code"]), (413, "too_large"))
        with self.assertRaises(EditError):
            self.runtime.tasks.read(Actor(1), self.project, query={"q": "\ud800"})

    def test_read_union_survives_sessions_without_mutating_tasks(self):
        identity = self.create().json["task_id"]
        url = self.base + f"/{identity}"
        before = self.member.get(url).json["task"]
        self.assertEqual(self.member.get(self.base + "?status=unread").json["total"], 1)
        for _ in range(2):
            self.assertEqual(
                self.member.put(
                    self.base + "/read-state",
                    json={"task_ids": [identity, identity, 999999]},
                ).json,
                {"success": True},
            )
        self.assertEqual(self.member.get(url).json["task"], before)
        self.assertEqual(self.member.get(self.base + "?status=unread").json["total"], 0)
        self.assertEqual(
            self.member.get(self.base).json["counts"]["relevant_unread"], 0
        )
        self.assertFalse(self.admin.get(self.base).json["tasks"][0]["is_seen"])
        another = self.app.test_client()
        fixture.authenticate(another, admin=False)
        self.assertTrue(another.get(self.base).json["tasks"][0]["is_seen"])
        with fixture.data().connection() as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM task_reads").fetchone()[0], 1
            )
            conn.execute("DELETE FROM translator_tasks WHERE id=?", (identity,))
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM task_reads").fetchone()[0], 0
            )

    def test_foreign_task_ids_are_ignored_and_current_access_is_required(self):
        identity = self.create().json["task_id"]
        other = self.runtime.projects.create(1, {'name': 'Other', 'folder': 'Other'})['id']
        with fixture.data().connection() as conn:
            foreign = insert_task(conn, other, title='Foreign', created_by=1).lastrowid
        self.assertEqual(
            self.member.put(
                self.base + "/read-state", json={"task_ids": [foreign]}
            ).status_code,
            200,
        )
        for headers in ({"X-CSRF-Token": "bad"}, {"Origin": "https://foreign.invalid"}):
            self.assertEqual(
                self.member.put(
                    self.base + "/read-state",
                    json={"task_ids": [identity]},
                    headers=headers,
                ).status_code,
                403,
            )
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(
            self.member.put(
                self.base + "/read-state", json={"task_ids": [identity]}
            ).status_code,
            403,
        )
        self.assertEqual(self.member.get(self.base).status_code, 403)
        with fixture.data().connection() as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM task_reads").fetchone()[0], 0
            )

    def test_guest_reads_are_session_scoped_and_password_rotation_revokes_access(self):
        identity = self.create().json["task_id"]
        fixture.data().patch_project_metadata(
            "Fixture", {"allow_guest_edit": True, "guest_password_hash": "first"}
        )
        other = self.app.test_client()
        for client in (self.guest, other):
            with client.session_transaction() as session:
                session[guest_grant_key(fixture.project_id('Fixture'))] = fixture.password_guest_stamp('Fixture')
            self.assertEqual(client.get(self.base).status_code, 200)
        self.assertEqual(
            self.guest.put(
                self.base + "/read-state", json={"task_ids": [identity]}
            ).status_code,
            200,
        )
        self.assertTrue(self.guest.get(self.base).json["tasks"][0]["is_seen"])
        self.assertFalse(other.get(self.base).json["tasks"][0]["is_seen"])
        fixture.data().patch_project_metadata(
            "Fixture", {"guest_password_hash": "rotated"}
        )
        self.assertEqual(
            self.guest.put(
                self.base + "/read-state", json={"task_ids": [identity]}
            ).status_code,
            401,
        )

    def test_failed_read_batch_rolls_back_then_can_be_retried(self):
        ids = self.seed(3)
        original = TasksRepository.mark_read

        def fail(repo, project, actor, identities):
            original(repo, project, actor, identities[:1])
            raise sqlite3.OperationalError("Synthetic interruption")

        with patch.object(TasksRepository, "mark_read", fail):
            self.assertEqual(
                self.admin.put(
                    self.base + "/read-state", json={"task_ids": ids}
                ).status_code,
                503,
            )
        self.assertEqual(self.admin.get(self.base + "?status=unread").json["total"], 3)
        self.assertEqual(
            self.admin.put(
                self.base + "/read-state", json={"task_ids": ids}
            ).status_code,
            200,
        )
        self.assertEqual(self.admin.get(self.base + "?status=unread").json["total"], 0)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"

    def setUp(self):
        # Stabilize only these concrete read/access tests after an observed
        # future-signed cookie; imported TaskFixtures and service clocks stay real.
        self.enterContext(patch('itsdangerous.timed.TimestampSigner.get_timestamp',
                                return_value=int(time.time())))
        Scenarios.setUp(self)


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"

    def setUp(self):
        self.enterContext(patch('itsdangerous.timed.TimestampSigner.get_timestamp',
                                return_value=int(time.time())))
        Scenarios.setUp(self)
