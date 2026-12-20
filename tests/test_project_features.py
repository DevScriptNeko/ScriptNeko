"""Real local/team policy transactions, session revocation and feature boundaries."""
from fixture_data import fixture_project_id

from fixture_data import FixtureData

from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4
import json
import sqlite3
import time
import test_plugin_app as fixture
from scriptneko.adapters.persistence.projects import ProjectsRepository
from scriptneko.services.edits import Actor, EditError

PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGP4/x8AAwAB//wl3FEAAAAASUVORK5CYII="
)
FIELDS = ("allow_chat", "allow_user_uploads", "stats_public", "allow_graphics", "revision")


class Scenarios:
    def setUp(self):
        # These feature/CAS cases do not test cookie age. The original verifier
        # observed a suite cookie signed 1.872s ahead of verification UTC.
        # Stabilize only signer ticks; session, ACL and service clocks stay real.
        self.enterContext(patch("itsdangerous.timed.TimestampSigner.get_timestamp",
                                return_value=int(time.time())))
        self.runtime = fixture.application._get_current_object()
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.data().grant(2, "Fixture", 1)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.url = fixture.project_features_url("Fixture")
        self.base = "/editor/Fixture/api/"

    def body(self, **changes):
        response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 200)
        return {key: response.json[key] for key in FIELDS} | changes

    def change(self, **values):
        response = self.admin.patch(self.url, json=self.body(**values))
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def test_defaults_atomic_write_retry_and_independent_metadata(self):
        before = self.body()
        self.assertEqual([before[key] for key in FIELDS[:3]], [True, True, False])
        guest_before = self.admin.get(fixture.guest_access_url("Fixture")).json
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"info_text": "keep", "plugin_state": {"nested": True}}
        )
        body = before | dict(
            allow_chat=False, allow_user_uploads=False, stats_public=True
        )
        first = self.admin.patch(self.url, json=body)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(self.admin.patch(self.url, json=body).json, first.json)
        meta = self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture"))
        self.assertEqual(
            (meta["info_text"], meta["plugin_state"]), ("keep", {"nested": True})
        )
        self.assertEqual(
            self.admin.get(fixture.guest_access_url("Fixture")).json, guest_before
        )
        self.assertEqual(set(first.json), {*FIELDS, "success", "project_id", "graphics_available"})

    def test_graphics_availability_is_actor_bound_on_read_write_retry_and_conflict(self):
        from scriptneko.domain.module_access import module_allowed

        original = self.body()
        disabled = self.change(allow_graphics=False)
        self.assertIs(disabled["graphics_available"], False)
        self.assertEqual(self.admin.get(self.url).json, disabled)
        enabled_body = {key: disabled[key] for key in FIELDS} | {"allow_graphics": True}
        enabled = self.admin.patch(self.url, json=enabled_body)
        self.assertEqual(enabled.status_code, 200, enabled.json)
        self.assertIs(enabled.json["graphics_available"], True)
        self.assertEqual(enabled.json["project_id"], self.project)
        self.assertNotEqual(enabled.json["revision"], disabled["revision"])
        # Exact desired-state retry still returns current effective authority.
        self.assertEqual(self.admin.patch(self.url, json=enabled_body).json, enabled.json)
        stale_body = {key: disabled[key] for key in FIELDS} | {"stats_public": True}
        conflict = self.admin.patch(self.url, json=stale_body)
        self.assertEqual(conflict.status_code, 409, conflict.json)
        self.assertEqual(conflict.json["current"], enabled.json)
        with self.runtime.project_work() as work:
            self.assertEqual(enabled.json["graphics_available"], module_allowed(
                work.connection, 1, self.project, "graphics",
                metadata=work.projects.get(self.project).metadata,
            ))
        for client, expected in ((self.member, 403), (self.guest, 401)):
            denied = client.get(self.url)
            self.assertEqual(denied.status_code, expected, denied.json)
            self.assertNotIn("graphics_available", denied.json)
        self.assertEqual(original["allow_chat"], enabled.json["allow_chat"])

    def test_read_only_availability_never_grants_over_a_failed_closed_ceiling(self):
        before = self.body(allow_graphics=True)
        enabled = self.admin.patch(self.url, json=before)
        self.assertEqual(enabled.status_code, 200, enabled.json)
        for value in (True, False, None, "true"):
            denied = self.admin.patch(self.url, json=before | {"graphics_available": value})
            self.assertEqual(denied.status_code, 400, denied.json)
        # Valid JSON with an invalid module shape must deny every effective
        # module even though the project's writable graphics flag stays true.
        with fixture.data().connection() as connection:
            connection.execute('''INSERT INTO project_module_access(project_id,revision,modules)
                VALUES (?,1,'{}') ON CONFLICT(project_id) DO UPDATE SET modules='{}' ''',
                               (self.project,))
            connection.commit()
        denied_scope = self.admin.get(self.url)
        self.assertEqual(denied_scope.status_code, 200, denied_scope.json)
        self.assertIs(denied_scope.json["allow_graphics"], True)
        self.assertIs(denied_scope.json["graphics_available"], False)
        # A no-op retry recomputes the current canonical ceiling; it cannot
        # replay the earlier positive availability as an authority grant.
        retry = self.admin.patch(self.url, json=before)
        self.assertEqual(retry.status_code, 200, retry.json)
        self.assertEqual(retry.json, denied_scope.json)

    def test_concurrent_writers_only_one_different_state_wins(self):
        before = self.body()
        barrier = Barrier(2)
        service = self.runtime.project_features

        def write(values):
            barrier.wait(timeout=5)
            try:
                return service.update(Actor(1), self.project, before | values)
            except EditError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(write, values)
                for values in [dict(allow_chat=False), dict(stats_public=True)]
            ]
            results = [future.result(timeout=10) for future in futures]
        self.assertEqual(results.count("conflict"), 1)
        winner = next(result for result in results if isinstance(result, dict))
        self.assertEqual(self.admin.get(self.url).json, winner)

    def test_current_admin_rechecked_even_for_idempotent_request(self):
        body = self.body()
        for column, value in [("role", "translator"), ("is_active", 0)]:
            with fixture.data().connection() as conn:
                conn.execute(
                    f"UPDATE translator_users SET {column}=? WHERE id=1", (value,)
                )
                conn.commit()
            with self.assertRaises(EditError) as error:
                self.runtime.project_features.update(Actor(1), self.project, body)
            self.assertEqual(error.exception.code, "forbidden")
            with fixture.data().connection() as conn:
                conn.execute(
                    "UPDATE translator_users SET role='admin',is_active=1 WHERE id=1"
                )
                conn.commit()

    def test_failure_after_sql_rolls_back_all_flags(self):
        before = self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture"))
        original = ProjectsRepository.patch

        def fail(repo, *args, **kwargs):
            original(repo, *args, **kwargs)
            raise sqlite3.OperationalError("private database details")

        body = self.body(allow_chat=False, allow_user_uploads=False, stats_public=True)
        with patch.object(ProjectsRepository, "patch", fail):
            result = self.admin.patch(self.url, json=body)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("private", result.get_data(as_text=True))
        self.assertEqual(self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture")), before)

    def test_validation_scope_csrf_removed_routes_and_openapi(self):
        from jsonschema import Draft202012Validator

        body = self.body()
        for value in [
            None,
            [],
            {},
            body | {"unknown": False},
            body | {"revision": "bad"},
        ]:
            self.assertEqual(self.admin.patch(self.url, json=value).status_code, 400)
        for field in FIELDS[:3]:
            for value in ["false", 0, 1, None, [], {}]:
                self.assertEqual(
                    self.admin.patch(self.url, json=body | {field: value}).status_code,
                    400,
                )
        for client, code in [(self.member, 403), (self.guest, 401)]:
            self.assertEqual(client.get(self.url).status_code, code)
            self.assertEqual(client.patch(self.url, json=body).status_code, code)
        csrf = self.admin.patch(self.url, json=body, headers={"X-CSRF-Token": "wrong"})
        self.assertEqual(csrf.status_code, 403)
        self.assertEqual(self.admin.get(self.url + "?folder=Other").status_code, 400)
        self.assertEqual(
            self.admin.get("/api/v1/projects/missing/features").status_code, 404
        )
        with self.assertRaises(EditError):
            self.runtime.project_features.read(Actor(1), "\ud800")
        for suffix in ["chat_enabled", "user_uploads", "stats_public"]:
            for method in ["GET", "POST"]:
                self.assertEqual(
                    self.admin.open(
                        self.base + suffix, method=method, json={}
                    ).status_code,
                    404,
                )
        schemas = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/project-features.openapi.json"
            ).read_text(encoding="utf-8")
        )["components"]["schemas"]
        for name, value in [
            ("Policy", self.admin.get(self.url).json),
            ("UpdatePolicy", body),
            ("Error", csrf.json),
        ]:
            Draft202012Validator.check_schema(schemas[name])
            Draft202012Validator(schemas[name]).validate(value)
        with self.runtime.project_work(write=True) as work:
            work.projects.retire(work.projects.get(self.project))
            work.commit()
        self.assertEqual(self.admin.patch(self.url, json=body).status_code, 404)

    def test_chat_toggle_applies_to_existing_sockets_http_and_group_unread(self):
        base = fixture.chat_url()
        socket = self.runtime.socketio.test_client(
            self.app, flask_test_client=self.member
        )
        self.addCleanup(socket.disconnect)
        group = self.admin.post(
            base + "/groups", json={"name": "Policy group", "member_ids": [2], "operation_id":uuid4().hex}
        ).json["group_id"]

        def send(text, expected=200):
            response = self.admin.post(
                base + f"/groups/{group}/messages", json={"body": text, "operation_id":uuid4().hex}
            )
            self.assertEqual(response.status_code, expected, response.json)

        send("before")
        self.assertTrue(
            any(
                event["name"] == "chat_group_message" for event in socket.get_received()
            )
        )
        self.assertEqual(self.member.get("/api/v1/chat/unread").json["count"], 1)
        self.change(allow_chat=False)
        socket.get_received()
        send("during", expected=403)
        direct = self.admin.post(
            base + "/users/2/messages", json={"body": "direct while disabled", "operation_id":uuid4().hex}
        )
        self.assertEqual(direct.status_code, 403, direct.json)
        self.assertFalse(
            any(event["name"].startswith("chat_") for event in socket.get_received())
        )
        for suffix in ["/contacts", "/users/1/messages", f"/groups/{group}/messages"]:
            for client in (self.admin, self.member):
                response = client.get(base + suffix)
                self.assertEqual(response.status_code, 403, response.json)
        for suffix, method, data in [
            ('/users/1/read-state','PUT',{'through_id':0}),
            ('/users/1/messages','POST',{'body':'blocked','operation_id':uuid4().hex}),
            (f'/groups/{group}/messages','POST',{'body':'blocked','operation_id':uuid4().hex}),
        ]:
            self.assertEqual(self.member.open(base+suffix,method=method,json=data).status_code,403)
        self.assertEqual(self.member.get("/api/v1/chat/unread").json["count"], 0)
        self.change(allow_chat=True)
        self.assertEqual(self.member.get("/api/v1/chat/unread").json["count"], 1)
        messages = self.member.get(base + f"/groups/{group}/messages").json[
            "messages"
        ]
        self.assertEqual(
            [message["body"] for message in messages], ["before"]
        )
        direct = self.member.get(base + "/users/1/messages")
        self.assertEqual(direct.status_code, 200, direct.json)
        self.assertEqual(direct.json["messages"], [])
        send("after")
        self.assertTrue(
            any(
                event["name"] == "chat_group_message" for event in socket.get_received()
            )
        )
        fixture.data().revoke(2, "Fixture")
        send("revoked")
        self.assertFalse(
            any(
                event["name"] == "chat_group_message" for event in socket.get_received()
            )
        )

    def test_upload_policy_keeps_existing_files_admin_and_guest_boundaries(self):
        self.runtime.editing.import_units(
            Actor(1),
            *FixtureData(self.runtime.paths.database).document("Fixture", "a.json"),
            [{"unit_id": "a", "source_text": "Hello", "order": 0}],
        )
        entry = self.runtime.editing.entries(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))[0]["id"]
        url = fixture.attachments_url('Fixture',entry)

        def upload(client):
            return client.post(url, data={"file": (BytesIO(PNG), "policy.png"), 'operation_id':uuid4().hex})

        first = upload(self.member)
        self.assertEqual(first.status_code, 200)
        self.change(allow_user_uploads=False)
        self.assertEqual(upload(self.member).status_code, 403)
        self.assertEqual(upload(self.admin).status_code, 200)
        self.assertEqual(len(self.member.get(url).json["attachments"]), 2)
        fixture.patch_guest_policy(self.admin, "Fixture", allow_guest_edit=True)
        self.assertEqual(upload(self.guest).status_code, 403)
        self.change(allow_user_uploads=True)
        self.assertEqual(upload(self.member).status_code, 200)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
