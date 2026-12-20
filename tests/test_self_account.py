"""Own-account contracts against disposable local/team databases and real cookies."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
import json
import sqlite3
import test_plugin_app as fixture

BASE = "/api/v1/account"
OLD = "fixture-only-member-password"
NEW = "synthetic-new-password"


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.other, self.guest = [
            self.app.test_client() for _ in range(4)
        ]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        fixture.authenticate(self.other, admin=False)

    def change(self, client=None, **kwargs):
        return (client or self.member).post(
            BASE + "/password",
            json=kwargs.pop("json", dict(current_password=OLD, new_password=NEW)),
            **kwargs,
        )

    def test_read_is_allowlisted_current_and_does_not_issue_cookie(self):
        for client, uid, role in [
            (self.admin, 1, "admin"),
            (self.member, 2, "translator"),
        ]:
            response = client.get(BASE)
            self.assertEqual(response.status_code, 200, response.json)
            self.assertEqual(set(response.json), {"id", "username", "role"})
            self.assertEqual((response.json["id"], response.json["role"]), (uid, role))
            self.assertEqual(response.headers.getlist("Set-Cookie"), [])
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        fixture.data().account_role(2, "admin")
        self.assertEqual(self.member.get(BASE).json["role"], "admin")

    def test_change_revokes_all_old_cookies_without_overwriting_a_newer_login(self):
        before = fixture.credential_user(2)["password_hash"]
        response = self.change()
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(response.json, {"success": True, "requires_login": True})
        self.assertEqual(response.headers.getlist("Set-Cookie"), [])
        self.assertNotEqual(fixture.credential_user(2)["password_hash"], before)
        self.assertIsNone(fixture.verify_credentials("fixture-member", OLD))
        self.assertIsNotNone(fixture.verify_credentials("fixture-member", NEW))
        self.assertEqual(self.other.get(BASE).status_code, 401)
        # A lost response cannot result in a second write with the old session.
        current = fixture.credential_user(2)["password_hash"]
        self.assertEqual(self.change().status_code, 401)
        self.assertEqual(fixture.credential_user(2)["password_hash"], current)
        fixture.authenticate(self.member, admin=False)
        self.assertEqual(self.member.get(BASE).status_code, 200)

    def test_wrong_password_does_not_hash_or_mutate(self):
        before = fixture.credential_user(2)
        with patch.object(
            self.runtime.self_account,
            "hash_password",
            side_effect=AssertionError("must not hash"),
        ):
            response = self.change(
                json={"current_password": "wrong", "new_password": NEW}
            )
        self.assertEqual(response.status_code, 403, response.json)
        self.assertEqual(fixture.credential_user(2), before)
        self.assertEqual(self.member.get(BASE).status_code, 200)

    def test_validation_limits_csrf_origin_and_old_routes(self):
        for body in [
            None,
            [],
            {},
            {"current_password": OLD, "new_password": NEW, "user_id": 1},
            {"current_password": OLD, "new_password": "short"},
            {"current_password": OLD, "new_password": "a" * 1025},
            {"current_password": "a" * 1025, "new_password": NEW},
            {"current_password": None, "new_password": NEW},
            {"current_password": OLD, "new_password": 3},
            {"current_password": OLD, "new_password": "\ud800" * 6},
        ]:
            self.assertEqual(self.change(json=body).status_code, 400)
        self.assertEqual(self.member.get(BASE + "?user_id=1").status_code, 400)
        self.assertEqual(
            self.member.post(BASE + "/password?retry=true", json={}).status_code, 400
        )
        for headers in [
            {"X-CSRF-Token": ""},
            {"Origin": "https://other.invalid"},
            {"Sec-Fetch-Site": "cross-site"},
        ]:
            self.assertEqual(self.change(headers=headers).status_code, 403)
        with patch.object(
            self.runtime.self_account,
            "password",
            side_effect=AssertionError("oversize reached service"),
        ):
            response = self.member.post(
                BASE + "/password", data=" " * 20000, content_type="application/json"
            )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.member.get("/me").status_code, 404)
        self.assertEqual(self.member.post("/me/password", json={}).status_code, 404)

    def test_no_guest_inactive_or_retired_identity(self):
        self.assertEqual(self.guest.get(BASE).status_code, 401)
        self.assertEqual(self.change(self.guest).status_code, 401)
        fixture.data().active(2, False)
        self.assertEqual(self.change().status_code, 401)
        self.assertEqual(self.other.get(BASE).status_code, 401)

    def test_revoke_during_verification_precedes_even_wrong_password_diagnostic(self):
        def revoke(*args):
            fixture.data().active(2, False)
            return False

        with patch.object(
            self.runtime.self_account, "verify_password", side_effect=revoke
        ):
            response = self.change()
        self.assertEqual(response.status_code, 401)
        self.assertNotIn("incorrect", response.text)

    def test_admin_reset_during_hashing_wins_and_hashing_holds_no_write_lock(self):
        hash_password = self.runtime.self_account.hash_password

        def reset(password):
            # A separate SQLite writer must be able to commit during hashing.
            self.runtime.accounts.password(1, 2, "synthetic-admin-reset")
            return hash_password(password)

        with patch.object(
            self.runtime.self_account, "hash_password", side_effect=reset
        ):
            response = self.change()
        self.assertEqual(response.status_code, 401, response.json)
        self.assertIsNotNone(
            fixture.verify_credentials("fixture-member", "synthetic-admin-reset")
        )
        self.assertIsNone(fixture.verify_credentials("fixture-member", NEW))

    def test_deactivation_during_hashing_prevents_password_publication(self):
        before = fixture.credential_user(2)["password_hash"]
        hash_password = self.runtime.self_account.hash_password

        def revoke(password):
            fixture.data().active(2, False)
            return hash_password(password)

        with patch.object(
            self.runtime.self_account, "hash_password", side_effect=revoke
        ):
            self.assertEqual(self.change().status_code, 401)
        self.assertEqual(fixture.credential_user(2)["password_hash"], before)

    def test_two_password_changes_from_same_credentials_have_one_winner(self):
        barrier = Barrier(2)
        hash_password = self.runtime.self_account.hash_password

        def slow(password):
            result = hash_password(password)
            barrier.wait(timeout=5)
            return result

        def change(index):
            client = self.app.test_client()
            fixture.authenticate(client, admin=False)
            return self.change(
                client, json={"current_password": OLD, "new_password": NEW + str(index)}
            ).status_code

        with patch.object(self.runtime.self_account, "hash_password", side_effect=slow):
            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sorted(pool.map(change, [1, 2])), [200, 401])
        valid = [
            fixture.verify_credentials("fixture-member", NEW + str(i)) is not None
            for i in [1, 2]
        ]
        self.assertEqual(sum(valid), 1)

    def test_storage_failure_rolls_back_and_private_exceptions_are_redacted(self):
        before = fixture.credential_user(2)["password_hash"]
        with fixture.data().connection() as conn:
            conn.execute(
                "CREATE TRIGGER reject_password BEFORE UPDATE OF password_hash ON translator_users BEGIN SELECT RAISE(ABORT, 'PRIVATE SECRET'); END"
            )
        response = self.change()
        self.assertEqual(response.status_code, 503, response.json)
        self.assertNotIn("PRIVATE", response.text)
        self.assertEqual(fixture.credential_user(2)["password_hash"], before)
        with patch.object(
            self.runtime.self_account,
            "work",
            side_effect=sqlite3.OperationalError("PRIVATE PATH"),
        ):
            response = self.member.get(BASE)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("PRIVATE", response.text)

    def test_commit_acknowledgement_failure_is_resolved_by_reauthentication(self):
        from scriptneko.adapters.persistence.self_account import CredentialsUnitOfWork

        commit = CredentialsUnitOfWork.commit

        def lost(work):
            commit(work)
            raise OSError("PRIVATE COMMIT")

        with patch.object(CredentialsUnitOfWork, "commit", lost):
            response = self.change()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("PRIVATE", response.text)
        self.assertEqual(response.headers.getlist("Set-Cookie"), [])
        self.assertEqual(self.member.get(BASE).status_code, 401)
        self.assertIsNotNone(fixture.verify_credentials("fixture-member", NEW))

    def test_rate_limit_precedes_another_password_hash(self):
        with patch.object(
            self.runtime.self_account, "verify_password", return_value=False
        ) as verify:
            for _ in range(20):
                self.assertEqual(self.change().status_code, 403)
            self.assertEqual(self.change().status_code, 429)
            self.assertEqual(verify.call_count, 20)
        self.assertEqual(self.member.get(BASE).status_code, 200)

    def test_rotation_revokes_socket_and_existing_local_device_token(self):
        socket = self.runtime.socketio.test_client(
            self.app, flask_test_client=self.admin
        )
        try:
            self.assertTrue(
                socket.emit("account.v1.subscribe", {}, callback=True)["success"]
            )
            # Seed an already issued token even in team mode, where browser pairing is disabled.
            token = self.runtime.device_credentials.issue(1, fixture.project_id('Fixture'), "hook")
            result = self.change(
                self.admin,
                json={"current_password": "fixture-only-password", "new_password": NEW},
            )
            self.assertEqual(result.status_code, 200, result.json)
            self.assertFalse(
                socket.emit("account.v1.subscribe", {}, callback=True)["success"]
            )
            response = self.guest.get(
                '/api/v1/local-device/projects/' + fixture.project_id() + '/hook/handshake',
                headers={
                    "Authorization": "Bearer " + token,
                    "X-ScriptNeko-Device-API": '2',
                },
            )
            self.assertEqual(
                response.status_code, 403 if self.profile == "team" else 401
            )
            self.assertIsNone(
                self.runtime.device_credentials.validate(token, fixture.project_id('Fixture'), "hook")
            )
        finally:
            socket.disconnect()

    def test_schema_matches_account_success_and_failure(self):
        from jsonschema import Draft202012Validator

        spec = json.loads(
            (fixture.ROOT / "schemas/self-account.openapi.json").read_text(
                encoding="utf-8"
            )
        )
        responses = [
            ("Account", self.member.get(BASE)),
            ("Failure", self.change(json={})),
            ("PasswordChanged", self.change()),
        ]
        for name, response in responses:
            Draft202012Validator(
                {
                    "$ref": "#/components/schemas/" + name,
                    "components": spec["components"],
                }
            ).validate(response.json)


class LocalSelfAccountTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamSelfAccountTests(Scenarios, fixture.AppTestCase):
    profile = "team"
