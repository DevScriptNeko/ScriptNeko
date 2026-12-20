"""Current account scope, a coherent feed and bounded monotonic read commands."""
from fixture_data import fixture_project_id

import json
from pathlib import Path
import sqlite3
from unittest.mock import patch
from jsonschema import Draft202012Validator
from scriptneko.adapters.persistence.notifications import (
    NotificationsRepository,
    NotificationsWork,
)
from scriptneko.services.projects import ProjectError
import test_plugin_app as fixture
from fixture_data import context_snapshot


class NotificationScenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin, self.member, self.guest = (self.app.test_client() for _ in range(3))
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.admin.put("/api/v1/projects/" + self.project + "/members/2")
        self.other = self.runtime.projects.create(
            1, {"name": "Other", "folder": "Other"}
        )["id"]
        self.url = "/api/v1/notifications"

    def seed(
        self,
        *,
        user=2,
        folder="Fixture",
        unit="entry",
        message="Synthetic",
        date="2026-01-01 00:00:00",
    ):
        with fixture.data().connection() as conn:
            return conn.execute(
                """INSERT INTO translator_editor_notifications
                (user_id,project_id,target_kind,context_snapshot,message,from_username,created_at)
                VALUES (?,?,?,?,?,?,?)""",
                (user, fixture.project_id(folder), 'chat' if unit == 'chat' else 'none',
                 context_snapshot(conn, fixture.project_id(folder), notification=True),
                 message, "Bob's <literal>", date),
            ).lastrowid

    def state(self, identity):
        with fixture.data().connection() as conn:
            return conn.execute(
                "SELECT is_read FROM translator_editor_notifications WHERE id=?",
                (identity,),
            ).fetchone()[0]

    def all(self, snapshot, client=None):
        return (client or self.member).put(
            self.url + "/read-state", json={"snapshot": snapshot}
        )

    def test_feed_and_badge_share_snapshot_and_deterministic_first_10(self):
        ids = [self.seed(message=f"row {i}") for i in range(35)]
        hidden = self.seed(folder="Other")
        chat = self.seed(unit="chat")
        own_admin = self.seed(user=1)
        response = self.member.get(self.url)
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json["unread"], 35)
        self.assertEqual(
            [r["id"] for r in response.json["notifications"]], list(reversed(ids[-10:]))
        )
        self.assertEqual(
            response.json["notifications"][0]["from_username"], "Bob's <literal>"
        )
        self.assertEqual(self.all(response.json["snapshot"]).status_code, 200)
        self.assertEqual(self.member.get(self.url).json["unread"], 0)
        for identity in (hidden, chat, own_admin):
            self.assertEqual(self.state(identity), 0)
        self.assertTrue(all(self.state(identity) for identity in ids))

    def test_new_arrival_between_summary_and_rows_cannot_tear_read_snapshot(self):
        first = self.seed()
        with fixture.data().connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
        original = NotificationsRepository.latest

        def insert(repo, user, **options):
            self.seed(message="Concurrent arrival")
            return original(repo, user, **options)

        with patch.object(NotificationsRepository, "latest", insert):
            data = self.member.get(self.url).json
        self.assertEqual(data["unread"], 1)
        self.assertEqual([r["id"] for r in data["notifications"]], [first])
        self.assertEqual(self.all(data["snapshot"]).status_code, 200)
        self.assertEqual(self.member.get(self.url).json["unread"], 1)

    def test_identical_mark_all_retry_preserves_new_arrivals(self):
        old = self.seed()
        before = self.member.get(self.url).json
        newer = self.seed(message="Arrived after opening")
        for _ in range(2):
            self.assertEqual(self.all(before["snapshot"]).json, {"success": True})
        newest = self.seed()
        self.assertEqual(self.all(before["snapshot"]).status_code, 200)
        self.assertEqual(
            (self.state(old), self.state(newer), self.state(newest)), (1, 0, 0)
        )
        self.assertEqual(self.member.get(self.url).json["unread"], 2)

    def test_cursor_pages_cover_all_rows_without_gaps_duplicates_or_new_arrivals(self):
        ids = [self.seed(message=f"row {i}", date=f"2026-01-{1 + i // 6:02d} 00:00:00") for i in range(35)]
        first = self.member.get(self.url).json
        self.assertEqual(len(first["notifications"]), 10)
        arrival = self.seed(message="New arrival", date="2026-01-01 00:00:00")
        rows = first["notifications"]
        page = first
        for _ in range(10):
            cursor = page["next_cursor"]
            if cursor is None:
                break
            page = self.member.get(self.url, query_string={"cursor": cursor}).json
            self.assertTrue(page["success"], page)
            self.assertEqual(page["unread"], 36)
            self.assertEqual(page["snapshot"], first["snapshot"])
            self.assertLessEqual(len(page["notifications"]), 10)
            rows += page["notifications"]
        self.assertIsNone(page["next_cursor"])
        self.assertEqual([row["id"] for row in rows], list(reversed(ids)))
        self.assertNotIn(arrival, [row["id"] for row in rows])
        self.assertEqual(self.all(first["snapshot"]).status_code, 200)
        self.assertEqual(self.state(arrival), 0)

    def test_cursor_is_account_bound_scope_bound_and_distinct_from_read_all(self):
        for _ in range(15):
            self.seed()
        first = self.member.get(self.url).json
        cursor = first["next_cursor"]
        for value in ("", cursor + "x", first["snapshot"], "a" * 2049):
            self.assertEqual(self.member.get(self.url, query_string={"cursor": value}).status_code, 400)
        self.assertEqual(self.admin.get(self.url, query_string={"cursor": cursor}).status_code, 400)
        self.assertEqual(self.all(cursor).status_code, 400)
        self.assertEqual(self.member.get(self.url, query_string=[("cursor", cursor), ("cursor", cursor)]).status_code, 400)
        self.admin.delete("/api/v1/projects/" + self.project + "/members/2")
        self.assertEqual(self.member.get(self.url, query_string={"cursor": cursor}).status_code, 409)
        current = self.member.get(self.url).json
        self.assertEqual(current["notifications"], [])
        self.assertIsNone(current["next_cursor"])

    def test_committed_read_emits_private_invalidation_only_after_commit(self):
        identity = self.seed()
        emitted = []
        def changed(user_id):
            self.assertEqual(self.state(identity), 1)
            emitted.append(user_id)
        previous = self.runtime.notifications.changed
        self.runtime.notifications.changed = changed
        try:
            with patch.object(NotificationsWork, "commit", side_effect=sqlite3.OperationalError("unavailable")):
                self.assertEqual(self.member.put(f"{self.url}/{identity}/read-state", json={"read": True}).status_code, 503)
            self.assertEqual(emitted, [])
            self.assertEqual(self.member.put(f"{self.url}/{identity}/read-state", json={"read": True}).status_code, 200)
            self.assertEqual(emitted, [2])
            self.runtime.notifications.changed = lambda _user: (_ for _ in ()).throw(RuntimeError("offline"))
            with self.assertLogs("scriptneko.services.notification_events", "WARNING"):
                self.assertEqual(self.all(self.member.get(self.url).json["snapshot"]).status_code, 200)
        finally:
            self.runtime.notifications.changed = previous

    def test_scope_change_conflicts_and_retired_hidden_rows_remain_unread(self):
        visible = self.seed()
        hidden = self.seed(folder="Other")
        before = self.member.get(self.url).json
        self.admin.put("/api/v1/projects/" + self.other + "/members/2")
        self.assertEqual(self.all(before["snapshot"]).status_code, 409)
        self.assertEqual((self.state(visible), self.state(hidden)), (0, 0))
        snapshot = self.member.get(self.url).json["snapshot"]
        self.admin.delete("/api/v1/projects/" + self.project + "/members/2")
        self.assertEqual(self.all(snapshot).status_code, 409)
        self.assertEqual(
            self.member.put(
                f"{self.url}/{visible}/read-state", json={"read": True}
            ).status_code,
            404,
        )
        self.runtime.projects.retire(1, self.other, delete_folder=False)
        self.assertEqual(self.member.get(self.url).json["unread"], 0)
        self.assertEqual(self.admin.get(self.url).json["unread"], 0)
        self.assertEqual((self.state(visible), self.state(hidden)), (0, 0))
        self.admin.put("/api/v1/projects/" + self.project + "/members/2")
        self.assertEqual(self.member.get(self.url).json["unread"], 1)

    def test_read_state_is_owner_only_monotonic_and_idempotent(self):
        identity = self.seed()
        path = f"{self.url}/{identity}/read-state"
        self.assertEqual(self.admin.put(path, json={"read": True}).status_code, 404)
        for _ in range(2):
            self.assertEqual(
                self.member.put(path, json={"read": True}).json, {"success": True}
            )
        self.assertEqual(self.member.put(path, json={"read": False}).status_code, 400)
        self.assertEqual(self.state(identity), 1)

    def test_guest_disabled_account_and_csrf_cannot_read_or_write(self):
        identity = self.seed()
        token = self.member.get(self.url).json["snapshot"]
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        self.assertEqual(self.all(token, self.guest).status_code, 401)
        self.assertEqual(
            self.member.put(
                f"{self.url}/{identity}/read-state",
                json={"read": True},
                headers={"X-CSRF-Token": ""},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.member.put(
                self.url + "/read-state",
                json={"snapshot": token},
                headers={"Origin": "https://foreign.invalid"},
            ).status_code,
            403,
        )
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=2")
        self.assertEqual(self.member.get(self.url).status_code, 401)
        with self.assertRaises(ProjectError):
            self.runtime.notifications.mark_all(2, {"snapshot": token})
        for actor in (None, True, "2"):
            with self.assertRaises(ProjectError):
                self.runtime.notifications.read(actor)
        self.assertEqual(self.state(identity), 0)

    def test_bad_tokens_foreign_tokens_and_malformed_payloads(self):
        identity = self.seed()
        token = self.member.get(self.url).json["snapshot"]
        for value in ("", token + "x", "\ud800", "a" * 2049, None, 12):
            self.assertEqual(self.all(value).status_code, 400)
        self.assertEqual(
            self.all(self.admin.get(self.url).json["snapshot"]).status_code, 400
        )
        for body in ({}, [], {"snapshot": token, "through_id": 999}, {"read": True}):
            self.assertEqual(
                self.member.put(self.url + "/read-state", json=body).status_code, 400
            )
        for body in ({}, [], {"read": 1}, {"read": True, "user_id": 1}):
            self.assertEqual(
                self.member.put(
                    f"{self.url}/{identity}/read-state", json=body
                ).status_code,
                400,
            )
        self.assertEqual(self.member.get(self.url + "?limit=99").status_code, 400)
        self.assertEqual(
            self.member.put(
                f"{self.url}/9007199254740992/read-state", json={"read": True}
            ).status_code,
            400,
        )
        self.assertEqual(self.state(identity), 0)

    def test_failed_commit_rolls_back_all_rows_without_leaking_exception(self):
        identities = [self.seed(), self.seed()]
        token = self.member.get(self.url).json["snapshot"]
        with patch.object(
            NotificationsWork,
            "commit",
            side_effect=sqlite3.OperationalError("private-path"),
        ):
            response = self.all(token)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private-path", response.get_data(as_text=True))
        self.assertEqual([self.state(i) for i in identities], [0, 0])
        self.assertEqual(self.all(token).status_code, 200)

    def test_schema_cache_and_removed_routes(self):
        self.seed(unit=None)
        response = self.member.get(self.url)
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/notifications.openapi.json"
            ).read_text(encoding="utf-8")
        )
        Draft202012Validator(
            {"$ref": "#/components/schemas/Feed", "components": schema["components"]}
        ).validate(response.json)
        self.assertEqual(response.json["unread"], 1)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        for path, method in [
            ("/editor/api/notifications", "GET"),
            ("/editor/api/notifications/1/read", "POST"),
            ("/editor/api/notifications/read_all", "POST"),
        ]:
            self.assertEqual(self.admin.open(path, method=method).status_code, 404)


class LocalNotificationsTests(NotificationScenarios, fixture.AppTestCase):
    profile = "local"


class TeamNotificationsTests(NotificationScenarios, fixture.AppTestCase):
    profile = "team"
