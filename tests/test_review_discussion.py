"""Review v1 against real SQLite and sessions, in local and team profiles."""
from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch
from uuid import uuid4
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, Edit, EditError
from scriptneko.adapters.persistence.review_discussion import (
    ReviewRepository,
    ReviewWork,
)


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        for file in ("a.json", "nested/b.json"):
            self.runtime.editing.import_units(
                Actor(1), *fixture.document("Fixture", file), [{"unit_id": "one", "source_text": "Hello"}]
            )
        self.entry, self.other = self.runtime.editing.entries(fixture.project_id("Fixture"))
        self.project = self.entry["project_id"]
        self.runtime.projects.assign(1, self.project, 2)
        self.url = self.base(self.entry)

    @staticmethod
    def base(entry):
        return f"/api/v1/projects/{entry['project_id']}/documents/{entry['document_id']}/entries/{entry['id']}/review"

    def add(self, client=None, text="Literal <tag> 日本語", operation=None, url=None):
        return (client or self.admin).post(
            (url or self.url) + "/comments",
            json={"text": text, "operation_id": operation or uuid4().hex},
        )

    def count(self, table="translator_comments"):
        with fixture.data().connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]

    def test_historical_namespaces_ids_and_read_only_access(self):
        with fixture.data().connection() as conn:
            identity = conn.execute(
                "INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text,created_at) VALUES ('review',?,'one',2,'Historical','2000-01-01')",
                (self.entry["document_id"],),
            ).lastrowid
            conn.execute(
                "INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text) VALUES ('review',?,'one',1,'Other document')",
                (self.other["document_id"],),
            )
            conn.execute(
                "INSERT INTO translator_comments(kind,entry_id,user_id,comment_text) VALUES ('editor',?,1,'Dialogue only')",
                (self.entry["id"],),
            )
            conn.execute(
                "INSERT INTO translator_edit_history(document_id,unit_id,user_id,old_text,new_text,edited_at) VALUES (?,'one',NULL,'Before','Historical translation','2000-01-01')",
                (self.entry["document_id"],),
            )
            conn.commit()
            before = list(conn.iterdump())
        rows = self.member.get(self.url + "/comments").json["comments"]
        self.assertEqual(
            rows,
            [
                {
                    "id": identity,
                    "username": "fixture-member",
                    "comment_text": "Historical",
                    "created_at": "2000-01-01",
                    "can_delete": True,
                }
            ],
        )
        self.assertEqual(
            self.member.get(self.url + "/history").json["history"][0]["new_text"],
            "Historical translation",
        )
        self.assertEqual(
            self.member.get(self.base(self.other) + "/comments").json["comments"][0][
                "comment_text"
            ],
            "Other document",
        )
        with fixture.data().connection() as conn:
            self.assertEqual(list(conn.iterdump()), before)
        self.assertEqual(
            self.admin.delete(
                self.base(self.other) + f"/comments/{identity}"
            ).status_code,
            404,
        )
        self.assertEqual(self.count(), 3)

    def test_canonical_edit_projection_and_history_limit_order(self):
        with fixture.data().connection() as conn:
            for i in range(25):
                conn.execute(
                    "INSERT INTO translator_edit_history(document_id,unit_id,new_text,edited_at) VALUES (?,'one',?,'2000-01-01')",
                    (self.entry["document_id"], str(i)),
                )
            conn.commit()
        e = self.entry
        self.runtime.edits.apply(
            Actor(1),
            [
                Edit(
                    self.project,
                    e["document_id"],
                    e["id"],
                    e["revision"],
                    {"target_text": "New canonical text"},
                )
            ],
            uuid4().hex,
            surface="review",
        )
        rows = self.member.get(self.url + "/history").json["history"]
        self.assertEqual(len(rows), 20)
        self.assertEqual(rows[0]["new_text"], "New canonical text")
        self.assertEqual(rows[1]["new_text"], "24")
        self.assertEqual(self.count("translator_edit_history"), 26)

    def test_add_replay_collision_and_separation_from_dialogue_receipts(self):
        op = uuid4().hex
        first = self.add(operation=op)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(self.add(operation=op).json, first.json)
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.count("comment_operations"), 1)
        self.assertEqual(self.count("translator_editor_notifications"), 0)
        self.assertEqual(self.add(operation=op, text="Other").status_code, 409)
        self.assertEqual(
            self.add(operation=op, url=self.base(self.other)).status_code, 409
        )
        self.assertEqual(
            self.admin.post(
                fixture.discussion_url("Fixture", self.entry["id"]),
                json={"operation_id": op, "text": "Other"},
            ).status_code,
            409,
        )
        identity = first.json["comment_id"]
        self.assertEqual(
            self.admin.delete(self.url + f"/comments/{identity}").status_code, 200
        )
        self.assertEqual(self.add(operation=op).json, first.json)
        self.assertEqual(
            self.count(), 0, "Retry must never resurrect a deleted comment"
        )

    def test_parallel_same_operation_creates_one_comment(self):
        values = {"text": "Same operation", "operation_id": uuid4().hex}

        def add(_):
            return self.runtime.review_discussion.add(
                Actor(2),
                self.project,
                self.entry["document_id"],
                self.entry["id"],
                values,
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(add, range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(self.count(), 1)

    def test_author_admin_and_idempotent_delete(self):
        own = self.add(self.member).json["comment_id"]
        foreign = self.add().json["comment_id"]
        rows = self.member.get(self.url + "/comments").json["comments"]
        self.assertEqual([r["can_delete"] for r in rows], [True, False])
        self.assertEqual(
            self.member.delete(self.url + f"/comments/{foreign}").status_code, 403
        )
        for _ in range(2):
            self.assertEqual(
                self.member.delete(self.url + f"/comments/{own}").json,
                {"success": True},
            )
        newer = self.add(self.member).json["comment_id"]
        self.assertGreater(newer, own)
        self.assertEqual(
            self.member.delete(self.url + f"/comments/{own}").status_code, 200
        )
        self.assertEqual(self.count(), 2)
        self.assertEqual(
            self.admin.delete(self.url + f"/comments/{newer}").status_code, 200
        )

    def test_current_grant_disabled_user_and_replay_authority(self):
        op = uuid4().hex
        identity = self.add(self.member, operation=op).json["comment_id"]
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        for method, path, body in [
            ("GET", "/comments", None),
            ("GET", "/history", None),
            ("DELETE", f"/comments/{identity}", None),
            ("POST", "/comments", {"text": "Literal <tag> 日本語", "operation_id": op}),
        ]:
            self.assertEqual(
                self.member.open(self.url + path, method=method, json=body).status_code,
                403,
            )
        self.runtime.projects.assign(1, self.project, 2)
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=2")
            conn.commit()
        with self.assertRaises(EditError) as error:
            self.runtime.review_discussion.delete(
                Actor(2),
                self.project,
                self.entry["document_id"],
                self.entry["id"],
                identity,
            )
        self.assertEqual(error.exception.code, "forbidden")
        self.assertEqual(self.count(), 1)

    def test_guest_gate_does_not_grant_review_access(self):
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"allow_guest_edit": True, "guest_password_hash": ""}
        )
        self.assertEqual(
            self.guest.get(fixture.project_info_url("Fixture")).status_code, 200
        )
        self.assertEqual(self.guest.get(self.url + "/comments").status_code, 401)
        self.assertEqual(self.add(self.guest).status_code, 401)
        self.assertEqual(self.guest.delete(self.url + "/comments/123").status_code, 401)

    def test_project_document_scope_retirement_and_removed_routes(self):
        wrong = self.url.replace(self.entry["document_id"], self.other["document_id"])
        self.assertEqual(self.admin.get(wrong + "/history").status_code, 404)
        self.assertEqual(self.add(url=wrong).status_code, 404)
        other_project = self.runtime.projects.create(
            1, {"folder": "Other", "name": "Other"}
        )["id"]
        self.assertEqual(
            self.admin.get(
                self.url.replace(self.project, other_project) + "/comments"
            ).status_code,
            404,
        )
        for method, url in [
            ("GET", "/history/Fixture/a.json"),
            ("GET", "/comments/Fixture/a.json"),
            ("POST", "/comments/Fixture/a.json"),
            ("POST", "/comments/delete/1"),
        ]:
            self.assertEqual(self.admin.open(url, method=method).status_code, 404)
        self.assertEqual(
            self.admin.delete(
                "/api/v1/projects/" + self.project, json={"delete_folder": False}
            ).status_code,
            204,
        )
        self.assertEqual(self.admin.get(self.url + "/comments").status_code, 404)

    def test_validation_csrf_and_origin(self):
        good = {"text": "valid", "operation_id": uuid4().hex}
        for values in (
            None,
            [],
            {},
            good | {"extra": True},
            good | {"text": ""},
            good | {"text": 3},
            good | {"text": "x" * 10001},
            good | {"text": "\ud800"},
            good | {"operation_id": "short"},
        ):
            self.assertEqual(
                self.admin.post(self.url + "/comments", json=values).status_code, 400
            )
        self.assertEqual(
            self.admin.post(
                self.url + "/comments", json=good, headers={"X-CSRF-Token": "wrong"}
            ).status_code,
            403,
        )
        self.assertEqual(
            self.admin.post(
                self.url + "/comments",
                json=good,
                headers={"Origin": "https://untrusted.invalid"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.admin.get(self.url + "/history?unit_id=other").status_code, 400
        )
        self.assertEqual(
            self.admin.delete(self.url + "/comments/1", json={}).status_code, 400
        )
        self.assertEqual(
            self.admin.delete(self.url + "/comments/" + str(1 << 64)).status_code, 400
        )
        for actor in (Actor(True), Actor(1 << 64)):
            with self.assertRaises(EditError):
                self.runtime.review_discussion.comments(
                    actor, self.project, self.entry["document_id"], self.entry["id"]
                )
        self.assertEqual(self.count(), 0)

    def test_atomic_add_receipt_and_delete_rollback(self):
        for target in ("record", "commit"):
            owner = ReviewRepository if target == "record" else ReviewWork
            with patch.object(
                owner, target, side_effect=sqlite3.OperationalError("private path")
            ):
                result = self.add()
            self.assertEqual(result.status_code, 503)
            self.assertNotIn("private path", result.get_data(as_text=True))
            self.assertEqual((self.count(), self.count("comment_operations")), (0, 0))
        identity = self.add().json["comment_id"]
        with patch.object(
            ReviewWork, "commit", side_effect=sqlite3.OperationalError("private")
        ):
            self.assertEqual(
                self.admin.delete(self.url + f"/comments/{identity}").status_code, 503
            )
        self.assertEqual(self.count(), 1)

    def test_schema_matches_routes_and_real_responses(self):
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/review-discussion.openapi.json"
            ).read_text(encoding="utf-8")
        )
        saved = self.add().json
        with fixture.data().connection() as conn:
            conn.execute(
                "UPDATE translator_comments SET created_at=NULL WHERE id=?",
                (saved["comment_id"],),
            )
            conn.execute(
                "INSERT INTO translator_edit_history(document_id,unit_id,new_text,edited_at) VALUES (?,'one','Undated history',NULL)",
                (self.entry["document_id"],),
            )
            conn.commit()
        for value, name in [
            (saved, "CommentSaved"),
            (self.member.get(self.url + "/comments").json, "Comments"),
            (self.member.get(self.url + "/history").json, "HistoryPage"),
            (
                self.admin.delete(self.url + f"/comments/{saved['comment_id']}").json,
                "Deleted",
            ),
            (self.add(text="").json, "Error"),
        ]:
            definition = schema["components"]["schemas"][name] | {
                "components": schema["components"]
            }
            Draft202012Validator.check_schema(definition)
            Draft202012Validator(definition).validate(value)
        routes = {
            r.rule
            for r in self.app.url_map.iter_rules()
            if r.endpoint.startswith("review_discussion_v1.")
        }
        self.assertEqual(len(routes), 3)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
