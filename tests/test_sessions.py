"""Real cookies and SQLite; session lifecycle in disposable local/team installations."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
import test_plugin_app as fixture
from scriptneko.services.sessions import LIFETIME

BASE = "/api/v1/session"


class Scenarios:
    def test_guest_grant_survives_viewing_login_but_not_account_switch(self):
        with self.client.session_transaction() as stored:
            stored["guest_unlocked_Fixture"] = "synthetic-project-stamp"
        self.client.get("/login")
        with self.client.session_transaction() as stored:
            self.assertEqual(
                stored["guest_unlocked_Fixture"], "synthetic-project-stamp"
            )
        self.assertEqual(self.login().status_code, 200)
        with self.client.session_transaction() as stored:
            self.assertNotIn("guest_unlocked_Fixture", stored)

    def test_missing_username_uses_dummy_hash_without_issuing_cookie(self):
        with patch.object(
            self.runtime.sessions, "verify_password", return_value=False
        ) as verify:
            response = self.login(username="not-a-fixture-user")
        self.assertEqual(response.status_code, 401)
        verify.assert_called_once_with(
            self.runtime.sessions.dummy_hash, "fixture-only-member-password"
        )
        self.assertEqual(response.headers.getlist("Set-Cookie"), [])

    def test_public_dummy_password_never_issues_a_missing_account_cookie(self):
        verify_password = self.runtime.sessions.verify_password
        with patch.object(self.runtime.sessions, "verify_password", wraps=verify_password) as verify:
            response = self.login(username="not-a-fixture-user", password="not-a-user-credential")
        self.assertEqual(response.status_code, 401)
        verify.assert_called_once_with(self.runtime.sessions.dummy_hash, "not-a-user-credential")
        self.assertEqual(response.headers.getlist("Set-Cookie"), [])

    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.client = self.app.test_client()
        self.client.get("/login")

    def login(self, client=None, **changes):
        return (client or self.client).post(
            BASE + "/login",
            json=dict(
                username="fixture-member",
                password="fixture-only-member-password",
                challenges={},
            )
            | changes,
        )

    def copy(self, client=None):
        other = self.app.test_client()
        other.set_cookie("session", (client or self.client).get_cookie("session").value)
        return other

    def test_login_logout_revokes_copied_cookie_and_socket_but_not_other_device(self):
        self.assertEqual(self.login().status_code, 200)
        copied = self.copy()
        independent = self.app.test_client()
        fixture.authenticate(independent, admin=False)
        socket = self.runtime.socketio.test_client(
            self.app, flask_test_client=self.client
        )
        try:
            self.assertTrue(
                socket.emit("account.v1.subscribe", {}, callback=True)["success"]
            )
            fixture.data().grant(2, "Fixture", 1)
            bearer = self.runtime.device_credentials.issue(2, fixture.project_id('Fixture'), "hook")
            result = self.client.post(BASE + "/logout", json={})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.headers.getlist("Set-Cookie"), [])
            self.assertEqual(copied.get("/api/v1/account").status_code, 401)
            self.assertFalse(
                socket.emit("account.v1.subscribe", {}, callback=True)["success"]
            )
            self.assertEqual(independent.get("/api/v1/account").status_code, 200)
            fixture.data().grant(2, "Fixture", 1)
            self.assertIsNotNone(
                self.runtime.device_credentials.validate(bearer, fixture.project_id('Fixture'), "hook")
            )
            self.assertEqual(
                self.client.post(BASE + "/logout", json={}).status_code, 200
            )
        finally:
            socket.disconnect()

    def test_stale_read_and_late_logout_do_not_overwrite_new_login(self):
        self.assertEqual(self.login().status_code, 200)
        old = self.copy()
        self.client.post(BASE + "/logout", json={})
        self.client.get("/login")
        self.assertEqual(self.login().status_code, 200)
        for response in [
            old.get("/api/v1/account"),
            old.post(BASE + "/logout", json={}),
            old.get(BASE),
        ]:
            self.assertEqual(response.headers.getlist("Set-Cookie"), [])
        self.assertEqual(self.client.get("/api/v1/account").status_code, 200)

    def test_legacy_cookie_requires_login_and_deactivation_cannot_be_undone_by_reactivation(
        self,
    ):
        fixture.authenticate(self.client, admin=False)
        with self.client.session_transaction() as stored:
            stored.pop("auth_session")
        self.assertEqual(self.client.get("/api/v1/account").status_code, 401)
        self.client.get("/login")
        self.assertEqual(self.login().status_code, 200)
        fixture.data().active(2, False)
        fixture.data().active(2, True)
        self.assertEqual(self.client.get("/api/v1/account").status_code, 401)

    def test_expiry_and_restart_use_persisted_registry(self):
        self.assertEqual(self.login().status_code, 200)
        from scriptneko.services.sessions import Sessions

        service = self.runtime.sessions
        restored = Sessions(
            service.work,
            service.verify_password,
            service.stamp,
            service.challenges,
            service.dummy_hash,
            service.clock,
        )
        with self.client.session_transaction() as stored:
            credentials = dict(stored)
        self.assertEqual(restored.current(credentials)["id"], 2)
        restored.clock = lambda: service.clock() + LIFETIME + 1
        self.assertIsNone(restored.current(credentials))

    def test_challenge_precedes_password_and_private_failures_are_redacted(self):
        with (
            patch.object(self.runtime.sessions, "challenges", return_value=False),
            patch.object(self.runtime.sessions, "verify_password") as verify,
        ):
            self.assertEqual(self.login().status_code, 403)
            verify.assert_not_called()
        with patch.object(
            self.runtime.sessions,
            "challenges",
            side_effect=RuntimeError("PRIVATE SECRET"),
        ):
            response = self.login()
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("PRIVATE", response.text)

    def test_current_credentials_are_rechecked_after_password_verification(self):
        verify = self.runtime.sessions.verify_password

        def reset(encoded, password):
            result = verify(encoded, password)
            self.runtime.accounts.password(1, 2, "synthetic-reset-password")
            return result

        with patch.object(self.runtime.sessions, "verify_password", side_effect=reset):
            self.assertEqual(self.login().status_code, 401)
        self.assertEqual(
            self.client.get(BASE).json, {"authenticated": False, "user": None}
        )

    def test_same_form_concurrent_login_has_one_winner(self):
        first, second = self.copy(), self.copy()
        barrier = Barrier(2)
        verify = self.runtime.sessions.verify_password

        def wait(*args):
            result = verify(*args)
            barrier.wait(timeout=5)
            return result

        with (
            patch.object(self.runtime.sessions, "verify_password", side_effect=wait),
            ThreadPoolExecutor(2) as pool,
        ):
            codes = list(
                pool.map(lambda client: self.login(client).status_code, [first, second])
            )
        self.assertEqual(sorted(codes), [200, 409])

    def test_commit_ack_loss_does_not_allow_replaying_form(self):
        from scriptneko.adapters.persistence.sessions import SessionsWork

        commit = SessionsWork.commit

        def lost(work):
            commit(work)
            raise OSError("PRIVATE ACK")

        with patch.object(SessionsWork, "commit", lost):
            self.assertEqual(self.login().status_code, 503)
        self.assertEqual(self.login().status_code, 409)
        self.client.get("/login")
        self.assertEqual(self.login().status_code, 200)

    def test_rollback_preserves_login_form_and_logout_state(self):
        with fixture.data().connection() as conn:
            conn.execute(
                "CREATE TRIGGER reject_session BEFORE INSERT ON browser_sessions BEGIN SELECT RAISE(ABORT,'PRIVATE'); END"
            )
        response = self.login()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("PRIVATE", response.text)
        with fixture.data().connection() as conn:
            conn.execute("DROP TRIGGER reject_session")
        self.assertEqual(self.login().status_code, 200)
        with fixture.data().connection() as conn:
            conn.execute(
                "CREATE TRIGGER reject_logout BEFORE UPDATE ON browser_sessions BEGIN SELECT RAISE(ABORT,'PRIVATE'); END"
            )
        self.assertEqual(self.client.post(BASE + "/logout", json={}).status_code, 503)
        self.assertEqual(self.client.get("/api/v1/account").status_code, 200)

    def test_logout_during_own_password_hash_blocks_write(self):
        fixture.authenticate(self.client, admin=False)
        with self.client.session_transaction() as stored:
            token = stored["auth_session"]
        before = fixture.credential_user(2)["password_hash"]
        original = self.runtime.self_account.hash_password

        def revoke(password):
            self.runtime.sessions.logout(token)
            return original(password)

        with patch.object(
            self.runtime.self_account, "hash_password", side_effect=revoke
        ):
            response = self.client.post(
                "/api/v1/account/password",
                json={
                    "current_password": "fixture-only-member-password",
                    "new_password": "synthetic-new-password",
                },
            )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(fixture.credential_user(2)["password_hash"], before)

    def test_validation_csrf_limits_and_retired_routes(self):
        for data in [
            {"username": None},
            {"password": "a" * 1025},
            {"password": "\ud800"},
            {"challenges": []},
            {"user_id": 1},
        ]:
            self.assertEqual(self.login(**data).status_code, 400)
        for headers in [
            {"X-CSRF-Token": ""},
            {"X-CSRF-Token": "ą"},
            {"Origin": "https://outside.invalid"},
        ]:
            self.assertEqual(
                self.client.post(BASE + "/login", json={}, headers=headers).status_code,
                403,
            )
        self.assertEqual(
            self.client.post(
                BASE + "/login", data=" " * 40000, content_type="application/json"
            ).status_code,
            413,
        )
        self.assertEqual(self.client.post("/login", json={}).status_code, 405)
        self.assertEqual(self.client.post("/logout", json={}).status_code, 404)
        self.assertEqual(self.client.get(BASE + "?user_id=1").status_code, 400)
        self.assertEqual(
            self.client.post(BASE + "/logout", json={"user_id": 1}).status_code, 400
        )
        import json
        from jsonschema import Draft202012Validator

        spec = json.loads(
            (fixture.ROOT / "schemas/sessions.openapi.json").read_text(encoding="utf-8")
        )
        for name, response in [
            ("State", self.client.get(BASE)),
            ("Failure", self.login(password="wrong")),
            ("Success", self.login()),
            ("State", self.client.get(BASE)),
            ("Success", self.client.post(BASE + "/logout", json={})),
        ]:
            Draft202012Validator(
                {
                    "$ref": "#/components/schemas/" + name,
                    "components": spec["components"],
                }
            ).validate(response.json)

    def test_login_rate_limit_and_safe_redirect(self):
        with patch.object(
            self.runtime.sessions, "verify_password", return_value=False
        ) as verify:
            for _ in range(20):
                self.assertEqual(self.login().status_code, 401)
            self.assertEqual(self.login().status_code, 429)
            self.assertEqual(verify.call_count, 20)
        from scriptneko.adapters.http.sessions import safe_next

        for raw in [
            "//outside.invalid",
            "/\\outside",
            "https://outside.invalid",
            "/a\n",
            4,
            None,
        ]:
            self.assertIsNone(safe_next(raw))
        self.assertEqual(safe_next("/editor/Fixture/?a=1"), "/editor/Fixture/?a=1")


class LocalSessionsTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamSessionsTests(Scenarios, fixture.AppTestCase):
    profile = "team"
