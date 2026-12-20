from fixture_data import fixture_project_id
from scriptneko.services.guest_entry import guest_grant_key
"""Real local/team sessions, comments, guest revocation and atomic notifications."""
from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
import sqlite3
from unittest.mock import patch
from uuid import uuid4
import json
from pathlib import Path
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.adapters.persistence.dialogue_discussion import (
    DiscussionRepository,
    DiscussionWork,
)


class Scenarios:
    def test_invalid_unicode_is_rejected_before_receipt_and_valid_json_pair_roundtrips(self):
        baseline = self.counts()
        for value in ('\ud800', '\udfff'):
            response = self.post(text=value)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.json['code'], 'invalid')
            self.assertEqual(self.counts(), baseline)
            with self.assertRaises(EditError) as error:
                self.runtime.discussion.add(Actor(1), self.project, self.entry['id'],
                                            {'text': value, 'operation_id': uuid4().hex})
            self.assertEqual(error.exception.code, 'invalid')
            self.assertEqual(self.counts(), baseline)
        value = 'Zażółć 🐈\nDrugi wiersz'
        operation = uuid4().hex
        # ensure_ascii emits the legal JSON surrogate pair for the emoji.
        body = json.dumps({'text': value, 'operation_id': operation}, ensure_ascii=True)
        saved = self.admin.post(self.url, data=body, content_type='application/json')
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.post(text=value, operation=operation).json, saved.json)
        self.assertEqual(self.member.get(self.url).json['comments'][0]['comment_text'], value)
        self.assertEqual(self.counts(), tuple(a + b for a, b in zip(baseline, (1, 0, 1))))

    def test_public_schema_matches_real_reads_write_and_error(self):
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/dialogue-discussion.openapi.json"
            ).read_text()
        )
        definitions = schema["components"]["schemas"]
        samples = [
            (self.post().json, "CommentSaved"),
            (self.member.get(self.url).json, "Comments"),
            (self.member.get(self.history).json, "HistoryPage"),
            (self.admin.get(fixture.discussion_url("Fixture")).json, "ActivityPage"),
            (self.member.get(fixture.discussion_url("Fixture")).json, "Error"),
        ]
        for data, name in samples:
            validator = definitions[name] | {"components": schema["components"]}
            Draft202012Validator.check_schema(validator)
            Draft202012Validator(validator).validate(data)

    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.runtime.projects.assign(
            1, self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"], 2
        )
        self.runtime.editing.import_units(
            Actor(1),
            *fixture.document("Fixture", "a.json"),
            [{"unit_id": "one", "source_text": "Hello", "order": 0}],
        )
        self.entry = self.runtime.editing.entries(fixture.project_id("Fixture"))[0]
        self.project = self.entry["project_id"]
        self.url = fixture.discussion_url("Fixture", self.entry["id"])
        self.history = fixture.discussion_url("Fixture", self.entry["id"], "history")

    def post(self, client=None, text="@all Literal <tag>", operation=None):
        return (client or self.admin).post(
            self.url, json={"text": text, "operation_id": operation or uuid4().hex}
        )

    def counts(self):
        with fixture.data().connection() as conn:
            return tuple(
                conn.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                for table in (
                    "translator_comments",
                    "translator_editor_notifications",
                    "comment_operations",
                )
            )

    def test_atomic_mentions_replay_and_token_collision(self):
        operation = uuid4().hex
        result = self.post(operation=operation)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.counts(), (1, 1, 1))
        self.assertEqual(self.post(operation=operation).json, result.json)
        self.assertEqual(self.counts(), (1, 1, 1))
        self.assertEqual(
            self.post(text="Different", operation=operation).status_code, 409
        )
        self.assertEqual(
            self.member.get(self.url).json["comments"][0]["comment_text"],
            "@all Literal <tag>",
        )
        notification = self.member.get("/api/v1/notifications").json[
            "notifications"
        ][0]
        self.assertEqual(
            (
                notification["entry_id"],
                notification["unit_id"],
                notification["file_key"],
            ),
            (self.entry["id"], "one", "a.json"),
        )

    def test_notification_events_follow_commit_and_do_not_repeat_receipts(self):
        emitted = []
        previous = self.runtime.discussion.notifications_changed
        def changed(recipient):
            self.assertEqual(self.counts(), (1, 1, 1))
            emitted.append(recipient)
        self.runtime.discussion.notifications_changed = changed
        try:
            operation = uuid4().hex
            with patch.object(DiscussionWork, 'commit', side_effect=sqlite3.OperationalError('Synthetic failed commit')):
                self.assertEqual(self.post(operation=operation).status_code, 503)
            self.assertEqual(emitted, [])
            saved = self.post(operation=operation)
            self.assertEqual(saved.status_code, 200, saved.json)
            self.assertEqual(emitted, [2])
            self.assertEqual(self.post(operation=operation).json, saved.json)
            self.assertEqual(emitted, [2])
        finally:
            self.runtime.discussion.notifications_changed = previous

    def test_notification_failure_and_commit_failure_leave_no_partial_write(self):
        original = DiscussionRepository.notify

        def fail(repo, *args):
            original(repo, *args)
            raise sqlite3.OperationalError("SECRET internal path")

        for owner, name, behavior in [
            (DiscussionRepository, "notify", fail),
            (DiscussionWork, "commit", sqlite3.OperationalError("SECRET")),
        ]:
            with patch.object(owner, name, side_effect=behavior, autospec=True):
                response = self.post()
                self.assertEqual(response.status_code, 503)
                self.assertNotIn("SECRET", response.get_data(as_text=True))
                self.assertEqual(self.counts(), (0, 0, 0))
        self.assertEqual(self.post().status_code, 200)

    def test_concurrent_duplicate_has_one_comment_and_notification(self):
        values = {"text": "@all concurrent", "operation_id": uuid4().hex}
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(
                    self.runtime.discussion.add,
                    Actor(1),
                    self.project,
                    self.entry["id"],
                    values,
                )
                for _ in range(2)
            ]
            results = [f.result(timeout=10) for f in futures]
        self.assertEqual(results[0], results[1])
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_current_acl_foreign_entry_and_service_boundary(self):
        self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})
        self.runtime.editing.import_units(
            Actor(1),
            *fixture.document("Other", "b.json"),
            [{"unit_id": "other", "source_text": "Other", "order": 0}],
        )
        other = self.runtime.editing.entries(fixture.project_id("Other"))[0]
        url = fixture.discussion_url("Fixture", other["id"])
        self.assertEqual(self.admin.get(url).status_code, 404)
        self.assertEqual(
            self.admin.post(
                url, json={"text": "x", "operation_id": uuid4().hex}
            ).status_code,
            404,
        )
        values = {"text": "x", "operation_id": uuid4().hex}
        self.runtime.discussion.add(Actor(2), self.project, self.entry["id"], values)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.get(self.url).status_code, 403)
        with self.assertRaises(EditError):
            self.runtime.discussion.add(
                Actor(2), self.project, self.entry["id"], values
            )
        self.assertEqual(self.counts()[0], 1)

    def test_guest_password_rotation_and_revocation_also_block_replay(self):
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"allow_guest_edit": True, "guest_password_hash": "first"}
        )
        self.assertEqual(self.guest.get(self.history).status_code, 401)
        with self.guest.session_transaction() as session:
            session[guest_grant_key(fixture.project_id('Fixture'))] = fixture.password_guest_stamp('Fixture')
        operation = uuid4().hex
        self.assertEqual(self.post(self.guest, operation=operation).status_code, 200)
        self.assertEqual(self.counts(), (1, 0, 1))
        self.assertEqual(self.guest.get(self.history).status_code, 200)
        self.assertEqual(
            self.guest.get(fixture.discussion_url("Fixture")).status_code, 401
        )
        FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"guest_password_hash": "second"})
        self.assertEqual(self.post(self.guest, operation=operation).status_code, 401)
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"guest_password_hash": "", "allow_guest_edit": False}
        )
        self.assertEqual(self.guest.get(self.url).status_code, 401)

    def test_mentions_target_active_members_once_and_never_the_sender(self):
        self.assertEqual(
            self.post(text="@user @USER @all @admin @nobody").status_code, 200
        )
        self.assertEqual(self.counts()[1], 1)
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=2")
        self.assertEqual(self.post(text="@all").status_code, 200)
        self.assertEqual(self.counts()[1], 1)

    def test_quoted_mentions_share_task_syntax_and_ignore_emails_escaped_names(self):
        literal = 'email@fixture-member \\@"fixture-member" @@all @fixture-member'
        self.assertEqual(self.post(text=literal).status_code, 200)
        self.assertEqual(self.counts(), (1, 0, 1))
        text = '@"fixture-member" @"FIXTURE-MEMBER" @"fixture-admin" @"Unknown Person"'
        operation = uuid4().hex
        response = self.post(text=text, operation=operation)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.post(text=text, operation=operation).json, response.json)
        self.assertEqual(self.counts(), (2, 1, 2))
        notification = self.member.get('/api/v1/notifications').json['notifications'][0]
        self.assertEqual((notification['target_kind'], notification['entry_id'], notification['from_user_id']),
                         ('entry', self.entry['id'], 1))

    def test_validation_csrf_origin_and_removed_routes(self):
        for values in (
            {},
            {"text": "x"},
            {"text": [], "operation_id": uuid4().hex},
            {"text": " " * 10, "operation_id": uuid4().hex},
            {"text": "x" * 10001, "operation_id": uuid4().hex},
            {"text": "x", "operation_id": "bad"},
            {"text": "x", "operation_id": uuid4().hex, "user_id": 2},
        ):
            self.assertEqual(self.admin.post(self.url, json=values).status_code, 400)
        for headers in ({"X-CSRF-Token": "bad"}, {"Origin": "https://foreign.invalid"}):
            self.assertEqual(
                self.admin.post(
                    self.url,
                    json={"text": "x", "operation_id": uuid4().hex},
                    headers=headers,
                ).status_code,
                403,
            )
        for method, path in [
            ("GET", f"comments/{self.entry['id']}"),
            ("POST", f"comments/{self.entry['id']}"),
            ("GET", f"history/{self.entry['id']}"),
            ("GET", "recent_edits"),
        ]:
            self.assertEqual(
                self.admin.open(
                    "/editor/Fixture/api/" + path,
                    method=method,
                    json={} if method == "POST" else None,
                ).status_code,
                404,
            )
        self.assertEqual(self.counts(), (0, 0, 0))

    def test_history_order_limit_and_review_comments_remain_separate(self):
        with fixture.data().connection() as conn:
            for i in range(23):
                conn.execute(
                    "INSERT INTO translator_editor_history(entry_id,user_id,old_text,new_text) VALUES (?,1,?,?)",
                    (self.entry["id"], "", str(i)),
                )
            conn.execute(
                "INSERT INTO translator_comments(kind,document_id,unit_id,user_id,comment_text) VALUES ('review',?,'one',1,'Review only')",
                (self.entry["document_id"],),
            )
        history = self.member.get(self.history).json["history"]
        self.assertEqual(
            [item["new_text"] for item in history], [str(i) for i in range(22, 2, -1)]
        )
        self.assertEqual(self.member.get(self.url).json["comments"], [])
        feed = self.admin.get(fixture.discussion_url("Fixture")).json
        self.assertEqual(feed["total"], 23)
        self.assertEqual(
            self.member.get(fixture.discussion_url("Fixture")).status_code, 403
        )


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
