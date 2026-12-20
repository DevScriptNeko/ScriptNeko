"""V3 task metadata, immutable retry and activity on real local/team databases."""

from dataclasses import replace
from pathlib import Path
import json
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from test_tasks import Scenarios as TaskFixtures
from scriptneko.adapters.persistence.tasks import TasksRepository
from scriptneko.adapters.persistence.migrations import MIGRATIONS, migrate
from scriptneko.adapters.persistence.sqlite import connect


class Scenarios:
    setUp = TaskFixtures.setUp
    create = TaskFixtures.create

    def task(self, **values):
        response = self.create(**values)
        self.assertEqual(response.status_code, 200, response.json)
        identity = response.json["task_id"]
        return identity, f"{self.base}/{identity}"

    def update(self, url, client=None, **values):
        return (client or self.admin).patch(url, json={"expected_revision": 0, "operation_id": uuid4().hex, **values})

    def test_full_metadata_edit_checklist_exact_retry_activity_and_assignment(self):
        identity, url = self.task(assigned_to=None, category="translation", priority="high", due_date="2026-12-01",
                                  labels=["QA", "Dialogi"], progress=20,
                                  checklist=[dict(id=uuid4().hex, text="Pierwszy rozdział", done=False)])
        before = self.member.get(url).json["task"]
        self.assertEqual((before["priority"], before["progress"], before["labels"]), ("high", 20, ["QA", "Dialogi"]))
        body = dict(title="Sprawdzenie rozdziału", body="Nowy opis", assigned_to=2, assign_everyone=False,
                    priority="urgent", due_date=None, progress=65, labels=["Review"],
                    checklist=[dict(before["checklist"][0], done=True)], expected_revision=0, operation_id=uuid4().hex)
        saved = self.admin.patch(url, json=body)
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(self.admin.patch(url, json=body).json, saved.json)
        row = self.member.get(url).json["task"]
        self.assertEqual((row["revision"], row["title"], row["progress"], row["checklist"][0]["done"]), (1, body["title"], 65, True))
        activity = self.member.get(url + "/activity").json
        self.assertEqual([item["action"] for item in activity["activity"]], ["created", "updated"])
        self.assertEqual(activity["activity"][-1]["changes"]["priority"], dict(before="high", after="urgent"))
        self.assertEqual(activity["activity"][-1]["changes"]["body"]["after"]["preview"], "Nowy opis")
        self.assertEqual(activity["total"], 2)
        notes = self.member.get("/api/v1/notifications").json["notifications"]
        self.assertEqual(len([note for note in notes if note["task_id"] == identity]), 1)
        conflict = self.update(url, title="Lost update")
        self.assertEqual((conflict.status_code, conflict.json["code"]), (409, "conflict"))
        changed = self.admin.patch(url, json=dict(body, title="Different intent"))
        self.assertEqual((changed.status_code, changed.json["code"]), (409, "operation_conflict"))

    def test_filter_sort_pages_and_board_statuses_are_real_and_scoped(self):
        first, _ = self.task(assigned_to=None, priority="low", due_date=None, labels=["UI"])
        second, second_url = self.task(priority="urgent", due_date="2020-01-01", labels=["QA"], category="testing")
        third, _ = self.task(assigned_to=None, assign_everyone=True, priority="high", due_date="2030-01-01", labels=["qa"])
        for query, expected in (
            ("priority=urgent", [second]), ("assignee=me", [second]), ("assignee=unassigned", [first]),
            ("assignee=everyone", [third]), ("assignee=2", [second]), ("label=Qa&sort=priority", [second, third]),
            ("due=overdue", [second]), ("due=unscheduled", [first]), ("sort=due", [second, third, first]),
            ("sort=priority", [second, third, first]), ("category=testing", [second]),
        ):
            client = self.member if "assignee=me" in query else self.admin
            response = client.get(self.base + "?" + query)
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual([row["id"] for row in response.json["tasks"]], expected, query)
        self.assertEqual(self.update(second_url, status="resolved").status_code, 200)
        self.assertEqual(self.admin.get(second_url).json["task"]["progress"], 100)
        self.assertEqual(self.admin.get(self.base + "?due=overdue").json["total"], 0)
        pages = [self.admin.get(self.base + f"?sort=priority&limit=1&offset={index}").json for index in range(3)]
        self.assertEqual([page["tasks"][0]["id"] for page in pages], [second, third, first])
        self.assertEqual([self.admin.get(self.base + "?status=" + status).json["total"] for status in
                          ("todo", "in_progress", "resolved")], [2, 0, 1])

    def test_validation_and_guest_authority(self):
        _, url = self.task(assigned_to=None)
        for values in (
            dict(priority="critical"), dict(due_date="2026-02-30"), dict(due_date="20261006"),
            dict(progress=True), dict(progress=101), dict(labels=["QA", "qa"]), dict(labels=["" ]),
            dict(labels=["x" * 41]), dict(checklist=[dict(id="short", text="Thing", done=False)]),
            dict(checklist=[dict(id=uuid4().hex, text="Thing", done=1)]),
            dict(title=""), dict(body="\ud800"), dict(assigned_to=2, assign_everyone=True),
            dict(status="resolved", progress=50),
        ):
            response = self.update(url, **values)
            self.assertEqual((response.status_code, response.json["code"]), (400, "invalid"), values)
        for query in ("priority=critical", "due=tomorrow", "sort=sql", "assignee=0", "assignee=true", "label=" + "x" * 41):
            self.assertEqual(self.admin.get(self.base + "?" + query).status_code, 400, query)
        fixture.set_guest_policy("Fixture", allow_guest_edit=True)
        for values in (dict(priority="high"), dict(title="Guest rewrite"), dict(assigned_to=2), dict(labels=["QA"])):
            response = self.update(url, client=self.guest, **values)
            self.assertEqual((response.status_code, response.json["code"]), (403, "sign_in_required"))
        self.assertEqual(self.update(url, client=self.guest, status="in_progress").status_code, 200)
        self.assertEqual(self.guest.get(url + "/activity").status_code, 200)
        self.assertEqual(self.update(url, assigned_to=99999, expected_revision=1).status_code, 403)

    def test_activity_pages_and_atomic_rollback_with_exact_reply(self):
        _, url = self.task()
        for revision in range(6):
            self.assertEqual(self.update(url, progress=revision + 1, expected_revision=revision).status_code, 200)
        reply = dict(text="Sprawdzone", operation_id=uuid4().hex)
        saved = self.member.post(url + "/comments", json=reply)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.member.post(url + "/comments", json=reply).json, saved.json)
        page = self.admin.get(url + "/activity?limit=3").json
        self.assertEqual((page["total"], page["offset"], len(page["activity"])), (8, 6, 2))
        self.assertEqual(self.admin.get(url + "/activity?around=1").status_code, 400)
        with patch.object(TasksRepository, "record_activity", side_effect=RuntimeError("Synthetic failure")):
            with self.assertRaises(RuntimeError):
                self.update(url, title="Rolled back", expected_revision=6)
        self.assertNotEqual(self.admin.get(url).json["task"]["title"], "Rolled back")
        self.assertEqual(self.admin.get(url + "/activity").json["total"], 8)
        token = dict(expected_revision=6, operation_id=uuid4().hex)
        self.assertEqual(self.admin.delete(url, json=token).status_code, 200)
        self.assertEqual(self.admin.delete(url, json=token).status_code, 200)
        self.assertEqual(self.admin.get(url + "/activity").status_code, 404)

    def test_historical_create_and_status_receipts_keep_the_same_fingerprint(self):
        # Commands created before V32 must replay; no alternative legacy writer is introduced.
        values = dict(command_version=2, title="Historical", body="", category="other", assigned_to=None,
                      assign_everyone=False, entry_id=None, document_id=None)
        from hashlib import sha256
        token = uuid4().hex
        fingerprint = sha256(json.dumps([self.project, None, "create", values], sort_keys=True).encode()).hexdigest()
        with fixture.data().connection() as conn:
            conn.execute("INSERT INTO task_operations(actor_key,operation_id,fingerprint,result) VALUES (?,?,?,?)",
                         ("user:1", token, fingerprint, json.dumps(dict(success=True, task_id=900, revision=0, operation_id=token))))
        response = self.admin.post(self.base, json=dict(values, operation_id=token))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["task_id"], 900)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"


class MigrationTests(TestCase):
    def test_v31_upgrade_atomicity_defaults_and_foreign_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "fixture.sqlite3"
            migrate(database, migrations=MIGRATIONS[:31])
            with connect(database) as conn:
                conn.execute("INSERT INTO projects(id,folder,storage_key,metadata) VALUES ('p','Fixture','fixture','{}')")
                snapshot = json.dumps(dict(version=1, project_id="p", folder="Fixture", document_id=None,
                                           entry_id=None, file_key=None, unit_id=None))
                conn.execute("INSERT INTO translator_tasks(project_id,title,status,context_snapshot) VALUES ('p','Retained','resolved',?)", (snapshot,))
            def fail(conn, projects_file):
                MIGRATIONS[31].apply(conn, projects_file)
                raise RuntimeError("Interrupted upgrade")
            with self.assertRaises(RuntimeError):
                migrate(database, migrations=(*MIGRATIONS[:31], replace(MIGRATIONS[31], apply=fail)))
            with connect(database) as conn:
                self.assertEqual(conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0], 31)
                self.assertNotIn("priority", [row["name"] for row in conn.execute("PRAGMA table_info(translator_tasks)")])
            self.assertEqual(migrate(database), len(MIGRATIONS) - 31)
            self.assertEqual(migrate(database), 0)
            with connect(database) as conn:
                row = dict(conn.execute("SELECT * FROM translator_tasks").fetchone())
                self.assertEqual((row["title"], row["priority"], row["progress"], row["revision"], row["labels"]),
                                 ("Retained", "normal", 100, 0, "[]"))
                self.assertEqual(list(conn.execute("PRAGMA foreign_key_check")), [])
