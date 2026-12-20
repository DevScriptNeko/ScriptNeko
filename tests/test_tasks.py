from fixture_data import fixture_project_id
from scriptneko.services.guest_entry import guest_grant_key
"""Task API acceptance on isolated local/team SQLite instances, including retries."""
from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sqlite3
from unittest.mock import patch
import time
from uuid import uuid4

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.adapters.persistence.tasks import TasksRepository, TasksWork


class Scenarios:
    def test_unrepresentable_ids_and_invalid_unicode_are_validation_errors(self):
        for fields in (
            {"assigned_to": 10**50},
            {"entry_id": 10**50},
            {"title": "\ud800"},
            {"body": "\ud800"},
            {"file_key": "\ud800"},
            {"unit_id": "\ud800"},
        ):
            response = self.create(**fields)
            self.assertEqual(response.status_code, 400, fields)
            self.assertEqual(response.json["code"], "invalid")
        self.assertEqual(self.admin.get(self.base + "/" + str(10**50)).status_code, 400)
        self.assertEqual(self.counts(), (0, 0, 0, 0))

    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.runtime.projects.assign(1, self.project, 2)
        self.runtime.editing.import_units(
            Actor(1),
            *fixture.document("Fixture", "a.json"),
            [{"unit_id": "one", "source_text": "Hello", "order": 0}],
        )
        self.entry = self.runtime.editing.entries(fixture.project_id("Fixture"))[0]
        self.base = fixture.tasks_url("Fixture")

    def create(self, client=None, **values):
        return (client or self.admin).post(
            self.base,
            json={
                "title": "Review <literal>",
                "command_version": 2,
                "assigned_to": 2,
                "entry_id": self.entry["id"],
                "document_id": self.entry["document_id"] if values.get("entry_id", self.entry["id"]) is not None else None,
                "operation_id": uuid4().hex,
                **values,
            },
        )

    def counts(self):
        with fixture.data().connection() as conn:
            return tuple(
                conn.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                for table in (
                    "translator_tasks",
                    "translator_task_comments",
                    "translator_editor_notifications",
                    "task_operations",
                )
            )

    def test_deleted_entry_detaches_task_and_notification_without_changing_history(self):
        response = self.create()
        self.assertEqual(response.status_code, 200, response.json)
        identity = response.json['task_id']
        with fixture.data().connection() as conn:
            task = dict(conn.execute('SELECT * FROM translator_tasks WHERE id=?', (identity,)).fetchone())
            note = dict(conn.execute('SELECT * FROM translator_editor_notifications WHERE task_id=?', (identity,)).fetchone())
            conn.execute('DELETE FROM translator_editor_entries WHERE id=?', (self.entry['id'],))
            after_task = dict(conn.execute('SELECT * FROM translator_tasks WHERE id=?', (identity,)).fetchone())
            after_note = dict(conn.execute('SELECT * FROM translator_editor_notifications WHERE id=?', (note['id'],)).fetchone())
        self.assertEqual(after_task, dict(task, entry_id=None))
        self.assertEqual(after_note, note)
        public = self.member.get('/api/v1/notifications').json['notifications'][0]
        self.assertTrue(public['target_available'])
        self.assertEqual(public['task_id'], identity)
        self.assertIsNone(public['entry_id'])
        self.assertNotIn('context_snapshot', public)

    def test_deleted_task_notification_never_falls_back_to_surviving_entry(self):
        response = self.create()
        self.assertEqual(response.status_code, 200, response.json)
        identity = response.json['task_id']
        with fixture.data().connection() as conn:
            before = dict(conn.execute('SELECT * FROM translator_editor_notifications WHERE task_id=?', (identity,)).fetchone())
            conn.execute('DELETE FROM translator_tasks WHERE id=?', (identity,))
            after = dict(conn.execute('SELECT * FROM translator_editor_notifications WHERE id=?', (before['id'],)).fetchone())
        self.assertEqual(after, dict(before, task_id=None, document_id=None, entry_id=None))
        public = self.member.get('/api/v1/notifications').json['notifications'][0]
        self.assertEqual(public['target_kind'], 'task')
        self.assertFalse(public['target_available'])
        for key in ('task_id', 'document_id', 'entry_id', 'file_key', 'unit_id', 'editor_url'):
            self.assertIsNone(public[key], key)

    def test_old_create_receipt_is_evidence_and_never_rehashed_as_new_command(self):
        operation = uuid4().hex
        with fixture.data().connection() as conn:
            conn.execute('INSERT INTO task_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)',
                         ('user:1', operation, 'opaque-original-command', '{ "success": true, "task_id": 999 }'))
            before = dict(conn.execute('SELECT * FROM task_operations').fetchone())
        for fields in ({}, {'command_version': 1}, {'command_version': True}):
            response = self.admin.post(self.base, json={'title': 'Historical draft', 'operation_id': operation, **fields})
            self.assertEqual((response.status_code, response.json['code']), (400, 'unsupported_command'))
        response = self.create(operation_id=operation)
        self.assertEqual((response.status_code, response.json['code']), (409, 'operation_conflict'))
        with fixture.data().connection() as conn:
            self.assertEqual(dict(conn.execute('SELECT * FROM task_operations').fetchone()), before)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM translator_tasks').fetchone()[0], 0)

    def test_create_reply_retry_and_delete_replay_preserve_receipts(self):
        token = uuid4().hex
        result = self.create(operation_id=token)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(self.create(operation_id=token).json, result.json)
        self.assertEqual(
            self.create(operation_id=token, title="Other").status_code, 409
        )
        url = f"{self.base}/{result.json['task_id']}"
        row = self.member.get(url).json["task"]
        self.assertEqual(
            (row["file_key"], row["unit_id"], row["revision"], row["can_delete"]),
            ("a.json", "one", 0, False),
        )
        note = self.member.get("/api/v1/notifications").json["notifications"][0]
        self.assertEqual(note["task_id"], row["id"])
        reply = {"text": "Reply <literal>", "operation_id": uuid4().hex}
        saved = self.member.post(url + "/comments", json=reply)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(
            self.member.post(url + "/comments", json=reply).json, saved.json
        )
        self.assertEqual(self.counts(), (1, 1, 1, 2))
        self.assertEqual(self.admin.get(url).json["task"]["revision"], 0)
        deletion = {"expected_revision": 0, "operation_id": uuid4().hex}
        deleted = self.admin.delete(url, json=deletion)
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.admin.delete(url, json=deletion).json, deleted.json)
        self.assertEqual(self.admin.get(url + "/comments").status_code, 404)
        self.assertEqual(self.counts(), (0, 0, 1, 3))
        # A lost reply acknowledgement can be recovered even after the task was deleted.
        self.assertEqual(
            self.member.post(url + "/comments", json=reply).json, saved.json
        )

    def test_metadata_revision_conflict_and_replay_do_not_overwrite(self):
        result = self.create()
        url = f"{self.base}/{result.json['task_id']}"
        change = {
            "status": "resolved",
            "expected_revision": 0,
            "operation_id": uuid4().hex,
        }
        first = self.member.patch(url, json=change)
        self.assertEqual(first.status_code, 200, first.json)
        self.assertEqual(first.json["revision"], 1)
        self.assertEqual(self.member.patch(url, json=change).json, first.json)
        stale = {
            "category": "code",
            "expected_revision": 0,
            "operation_id": uuid4().hex,
        }
        self.assertEqual(self.admin.patch(url, json=stale).status_code, 409)
        self.assertEqual(
            self.admin.delete(
                url, json={"expected_revision": 0, "operation_id": uuid4().hex}
            ).status_code,
            409,
        )
        self.assertEqual(
            self.admin.patch(url, json={**stale, "expected_revision": 1}).json[
                "revision"
            ],
            2,
        )
        row = self.admin.get(url).json["task"]
        self.assertEqual(
            (row["status"], row["category"], row["revision"]), ("resolved", "code", 2)
        )

    def test_write_and_notification_failure_rollback_all_rows(self):
        original = TasksRepository.notify

        def fail(repo, *args):
            original(repo, *args)
            raise sqlite3.OperationalError("SECRET database location")

        for owner, name, behavior in [
            (TasksRepository, "notify", fail),
            (TasksWork, "commit", sqlite3.OperationalError("SECRET database location")),
        ]:
            with patch.object(owner, name, side_effect=behavior, autospec=True):
                result = self.create()
                self.assertEqual(result.status_code, 503)
                self.assertNotIn("SECRET", result.get_data(as_text=True))
                self.assertEqual(self.counts(), (0, 0, 0, 0))
        self.assertEqual(self.create().status_code, 200)

    def test_concurrent_duplicate_commits_once_and_failed_hint_is_not_failed_write(
        self,
    ):
        values = {"command_version": 2, "title": "Concurrent", "assigned_to": 2, "operation_id": uuid4().hex}
        with patch.object(
            self.runtime.tasks, "publish", side_effect=RuntimeError("Offline socket")
        ) as publish:
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(
                    pool.map(
                        lambda _: self.runtime.tasks.mutate(
                            Actor(1), self.project, "create", values
                        ),
                        range(2),
                    )
                )
            self.assertEqual(results[0], results[1])
            publish.assert_called_once()
        self.assertEqual(self.counts(), (1, 0, 1, 1))

    def test_current_authority_checked_before_receipt_and_owner_deletion(self):
        values = {"command_version": 2, "title": "Owner", "operation_id": uuid4().hex}
        created = self.member.post(self.base, json=values).json
        url = f"{self.base}/{created['task_id']}"
        self.assertTrue(self.member.get(url).json["task"]["can_delete"])
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.post(self.base, json=values).status_code, 403)
        self.assertEqual(self.member.get(url).status_code, 403)
        with self.assertRaises(EditError):
            self.runtime.tasks.mutate(Actor(2), self.project, "create", values)
        self.runtime.projects.assign(1, self.project, 2)
        self.assertEqual(
            self.member.delete(
                url, json={"expected_revision": 0, "operation_id": uuid4().hex}
            ).status_code,
            200,
        )
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=2")
        with self.assertRaises(EditError):
            self.runtime.tasks.read(Actor(2), self.project)

    def test_guests_can_read_and_update_but_cannot_create_reply_or_delete(self):
        identity = self.create().json["task_id"]
        url = f"{self.base}/{identity}"
        self.assertEqual(self.guest.get(self.base).status_code, 401)
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"allow_guest_edit": True, "guest_password_hash": "first"}
        )
        self.assertEqual(self.guest.get(url).status_code, 401)
        with self.guest.session_transaction() as session:
            session[guest_grant_key(fixture.project_id('Fixture'))] = fixture.password_guest_stamp('Fixture')
        self.assertEqual(self.guest.get(url + "/comments").status_code, 200)
        self.assertFalse(self.guest.get(url).json["task"]["can_delete"])
        change = {
            "category": "story",
            "expected_revision": 0,
            "operation_id": uuid4().hex,
        }
        self.assertEqual(self.guest.patch(url, json=change).status_code, 200)
        self.assertEqual(self.create(client=self.guest).status_code, 403)
        self.assertEqual(
            self.guest.post(
                url + "/comments", json={"text": "Denied", "operation_id": uuid4().hex}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.guest.delete(
                url, json={"expected_revision": 1, "operation_id": uuid4().hex}
            ).status_code,
            403,
        )
        FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"guest_password_hash": "second"})
        self.assertEqual(self.guest.patch(url, json=change).status_code, 401)
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"guest_password_hash": "", "allow_guest_edit": False}
        )
        self.assertEqual(self.guest.get(url).status_code, 401)

    def test_foreign_context_and_inactive_or_outside_assignee_rejected(self):
        self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})
        self.runtime.editing.import_units(
            Actor(1),
            *fixture.document("Other", "b.json"),
            [{"unit_id": "foreign", "source_text": "Other", "order": 0}],
        )
        other = self.runtime.editing.entries(fixture.project_id("Other"))[0]
        self.assertEqual(self.create(entry_id=other["id"]).status_code, 404)
        for fields in [
            {"file_key": "b.json"},
            {"unit_id": "wrong"},
            {"entry_id": True},
            {"entry_id": None, "unit_id": "orphan"},
            {"entry_id": None, "file_key": "missing.json"},
        ]:
            self.assertEqual(self.create(**fields).status_code, 400, fields)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.create().status_code, 403)
        self.runtime.projects.assign(1, self.project, 2)
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=2")
        self.assertEqual(self.create().status_code, 403)
        self.assertEqual(
            self.create(assigned_to=1, entry_id=None, document_id=self.entry["document_id"]).status_code,
            200,
        )
        self.assertEqual(self.counts(), (1, 0, 0, 1))

    def test_validation_csrf_origin_and_removed_endpoints(self):
        for fields in [
            {"title": []},
            {"title": " "},
            {"title": "x" * 301},
            {"body": "x" * 100001},
            {"category": []},
            {"category": "unknown"},
            {"assign_everyone": 1},
            {"assigned_to": True},
            {"assign_everyone": True},
            {"operation_id": "bad"},
            {"created_by": 2},
        ]:
            self.assertEqual(self.create(**fields).status_code, 400, fields)
        for body in (None, [], {}, {"title": "Missing token"}):
            self.assertEqual(self.admin.post(self.base, json=body).status_code, 400)
        identity = self.create().json["task_id"]
        url = f"{self.base}/{identity}"
        for body in (
            {"status": "todo"},
            {"expected_revision": True, "status": "todo"},
            {"expected_revision": 0},
            {"expected_revision": 0, "status": []},
            {"expected_revision": 0, "created_by": 2},
        ):
            self.assertEqual(
                self.admin.patch(
                    url, json={**body, "operation_id": uuid4().hex}
                ).status_code,
                400,
            )
        for body in ({"text": []}, {"text": " "}, {"text": "x" * 10001}):
            self.assertEqual(
                self.admin.post(
                    url + "/comments", json={**body, "operation_id": uuid4().hex}
                ).status_code,
                400,
            )
        for headers in ({"X-CSRF-Token": "bad"}, {"Origin": "https://foreign.invalid"}):
            self.assertEqual(
                self.admin.post(
                    self.base,
                    json={"title": "Denied", "operation_id": uuid4().hex},
                    headers=headers,
                ).status_code,
                403,
            )
        for path, method in [
            ("tasks", "GET"),
            ("tasks", "POST"),
            ("tasks/1/status", "PATCH"),
            ("tasks/1/category", "PATCH"),
            ("tasks/1", "DELETE"),
            ("tasks/1/comments", "GET"),
            ("tasks/1/comments", "POST"),
        ]:
            self.assertEqual(
                self.admin.open(
                    "/editor/Fixture/api/" + path, method=method, json={}
                ).status_code,
                404,
            )

    def test_schema_matches_registered_routes_and_real_responses(self):
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1] / "schemas/tasks.openapi.json"
        ).read_text(encoding='utf-8')
        )
        created = self.create().json
        url = f"{self.base}/{created['task_id']}"
        samples = [
            (created, "Mutation"),
            (self.member.put(self.base + "/read-state", json={"task_ids": [created["task_id"]]}).json, "ReadStateResult"),
            (self.member.get(self.base).json, "Tasks"),
            (self.member.get(url).json, "TaskDetail"),
            (
                self.member.post(
                    url + "/comments",
                    json={"text": "Reply", "operation_id": uuid4().hex},
                ).json,
                "Mutation",
            ),
            (self.member.get(url + "/comments").json, "Comments"),
            (self.guest.get(url).json, "Error"),
        ]
        for data, name in samples:
            validator = schema["components"]["schemas"][name] | {
                "components": schema["components"]
            }
            Draft202012Validator.check_schema(validator)
            Draft202012Validator(validator).validate(data)
        actual = {}
        for rule in self.app.url_map.iter_rules():
            path = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", r"{\1}", rule.rule)
            actual.setdefault(path, set()).update(m.lower() for m in rule.methods)
        for path, operations in schema["paths"].items():
            self.assertTrue(
                set(operations) - {"parameters"} <= actual.get(path, set()), path
            )


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"

    def setUp(self):
        # These concrete cases exercise receipts/access, not cookie age. Keep
        # the shared Scenarios fixture imported by other test modules untouched.
        self.enterContext(patch('itsdangerous.timed.TimestampSigner.get_timestamp',
                                return_value=int(time.time())))
        Scenarios.setUp(self)


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"

    def setUp(self):
        self.enterContext(patch('itsdangerous.timed.TimestampSigner.get_timestamp',
                                return_value=int(time.time())))
        Scenarios.setUp(self)
