from scriptneko.services.guest_entry import guest_grant_key
"""GuestEntry/v1 on isolated local/team apps, including races and live sockets."""

from contextlib import contextmanager
from hashlib import sha256
import json
from unittest.mock import patch
from werkzeug.security import check_password_hash
from flask.testing import FlaskClient
import test_plugin_app as fixture
from scriptneko.services.guest_entry import GuestEntry
from scriptneko.services.guest_policy import password_stamp


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.service = self.runtime.guest_entry
        self.admin = self.app.test_client()
        self.guest = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.set_guest_policy("Fixture", password="fixture-password")
        self.project = fixture.project_id()
        self.url = fixture.guest_entry_url()

    def unlock(self, client=None, **changes):
        return (client or self.guest).post(
            self.url, json={"password": "fixture-password", **changes}
        )

    def test_old_folder_cookie_never_grants_access_even_when_folder_equals_an_id(self):
        from hashlib import sha256
        with fixture.data().connection() as conn:
            metadata = json.loads(conn.execute('SELECT metadata FROM projects WHERE id=?', (self.project,)).fetchone()[0])
        stamp = sha256(metadata['guest_password_hash'].encode()).hexdigest()
        with self.guest.session_transaction() as session:
            session['guest_unlocked_Fixture'] = stamp
            session['guest_unlocked_' + self.project] = stamp
        self.assertEqual(self.guest.get(fixture.file_catalog_url('Fixture')).status_code, 401)
        self.assertEqual(self.unlock().status_code, 200)
        with self.guest.session_transaction() as session:
            stamp = password_stamp(self.project, metadata)
            self.assertEqual(session[guest_grant_key(self.project)], stamp)
        with self.runtime.project_work(write=True) as work:
            work.connection.execute("UPDATE projects SET folder='MovedFixture',storage_key='movedfixture' WHERE id=?", (self.project,))
            work.commit()
        page = self.service.page(self.project, None, stamp)
        self.assertEqual((page['destination'], page['folder']), ('editor', 'MovedFixture'))
        self.assertEqual(self.guest.get(f'/api/v1/projects/{self.project}/files').status_code, 200)

    def test_contract_bootstrap_replay_and_no_account_creation(self):
        before = fixture.data().users()
        page = self.guest.get("/editor/Fixture/access").get_data(as_text=True)
        self.assertIn(self.project, page)
        with self.runtime.project_work() as work:
            metadata = work.projects.get(self.project).metadata
            encoded = metadata["guest_password_hash"]
        self.assertNotIn(encoded, page)
        first = self.unlock()
        self.assertEqual(first.status_code, 200, first.json)
        self.assertEqual(first.json, {"success": True, "project_id": self.project})
        self.assertIn("no-store", first.headers["Cache-Control"])
        self.assertEqual(self.unlock().json, first.json)
        self.assertEqual(fixture.data().users(), before)
        with self.guest.session_transaction() as session:
            self.assertEqual(
                session[guest_grant_key(self.project)], password_stamp(self.project, metadata)
            )
            self.assertNotIn("user_id", session)
            self.assertNotIn("fixture-password", json.dumps(dict(session)))
        self.assertEqual(self.guest.get("/editor/Fixture/access").status_code, 200)
        self.assertEqual(
            self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 200
        )
        self.assertEqual(
            self.guest.post(
                "/editor/Fixture/api/guest_login", json={"password": "fixture-password"}
            ).status_code,
            404,
        )

    def test_challenge_precedes_hash_and_receives_only_transport_ip(self):
        with (
            patch.object(
                self.service, "verify_challenges", return_value=False
            ) as challenge,
            patch.object(self.service, "check_password") as password,
        ):
            response = self.guest.post(
                self.url,
                json={
                    "password": "fixture-password",
                    "challenge_tokens": {"fixture": "token"},
                },
                headers={
                    "X-Forwarded-Proto": "https",
                    "X-Forwarded-For": "203.0.113.77",
                    "CF-Connecting-IP": "203.0.113.78",
                },
            )
        self.assertEqual(response.status_code, 403)
        password.assert_not_called()
        challenge.assert_called_once_with({"fixture": "token"}, "127.0.0.1")
        with self.guest.session_transaction() as session:
            self.assertNotIn(guest_grant_key(self.project), session)
        with patch.object(
            self.runtime.plugins, "verify_challenges", return_value=True
        ) as challenge:
            self.assertEqual(self.unlock().status_code, 200)
            challenge.assert_called_once()

    def test_plugin_and_password_work_are_outside_transaction(self):
        depth = 0

        @contextmanager
        def work():
            nonlocal depth
            with self.runtime.project_work() as unit:
                depth += 1
                try:
                    yield unit
                finally:
                    depth -= 1

        def challenge(tokens, ip):
            self.assertEqual(depth, 0)
            return True

        def password(encoded, value):
            self.assertEqual(depth, 0)
            return check_password_hash(encoded, value)

        service = GuestEntry(work, password, challenge, lambda _: None)
        self.assertEqual(
            service.unlock(
                self.project, {"password": "fixture-password"}, "127.0.0.1"
            ).project_id,
            self.project,
        )

    def test_rotation_during_challenge_rejects_verified_old_hash(self):
        def challenge(tokens, ip):
            fixture.set_guest_policy("Fixture", password="new-fixture-password")
            return True

        with patch.object(self.service, "verify_challenges", side_effect=challenge):
            response = self.unlock()
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(
            self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401
        )
        with self.guest.session_transaction() as session:
            self.assertNotIn(guest_grant_key(self.project), session)

    def test_disable_or_retire_during_hash_verification_never_grants_access(self):
        for action, expected in [("disable", 403), ("retire", 404)]:
            fixture.set_guest_policy("Fixture", allow_guest_edit=True)

            def verify(encoded, password):
                if action == "disable":
                    fixture.set_guest_policy("Fixture", allow_guest_edit=False)
                else:
                    with self.runtime.project_work(write=True) as work:
                        work.projects.retire(work.projects.get(self.project))
                        work.commit()
                return check_password_hash(encoded, password)

            with patch.object(self.service, "check_password", side_effect=verify):
                response = self.unlock()
            self.assertEqual(response.status_code, expected, response.json)
            with self.guest.session_transaction() as session:
                self.assertNotIn(guest_grant_key(self.project), session)

    def test_later_rotation_invalidates_stamp_even_after_service_return(self):
        original = self.service.unlock

        def rotate(*args, **kwargs):
            result = original(*args, **kwargs)
            fixture.set_guest_policy("Fixture", password="new-fixture-password")
            return result

        with patch.object(self.service, "unlock", side_effect=rotate):
            self.assertEqual(self.unlock().status_code, 200)
        self.assertEqual(
            self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401
        )

    def test_challenge_exception_and_storage_failure_are_safe_and_retryable(self):
        for port in ["verify_challenges", "check_password"]:
            with patch.object(
                self.service, port, side_effect=RuntimeError("private password/token")
            ):
                response = self.unlock()
            self.assertEqual(response.status_code, 503)
            self.assertNotIn("private", response.get_data(as_text=True))
        import sqlite3

        with patch.object(
            self.service, "work", side_effect=sqlite3.OperationalError("private path")
        ):
            response = self.unlock()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private", response.get_data(as_text=True))
        self.assertEqual(self.unlock().status_code, 200)

    def test_request_limits_exact_fields_and_unicode(self):
        invalid = [
            {},
            {"password": ""},
            {"password": False},
            {"password": "x" * 1025},
            {"password": "\ud800"},
            {"password": "ok", "unknown": True},
            {"password": "ok", "challenge_tokens": []},
            {"password": "ok", "challenge_tokens": {"fixture": False}},
            {"password": "ok", "challenge_tokens": {"fixture": "x" * 8193}},
            {"password": "ok", "challenge_tokens": {"x" * 129: "token"}},
            {"password": "ok", "challenge_tokens": {"fixture": "\ud800"}},
            {"password": "ok", "challenge_tokens": {str(i): "" for i in range(33)}},
        ]
        with patch.object(self.service, "verify_challenges") as verify:
            for body in invalid:
                self.assertEqual(
                    self.guest.post(self.url, json=body).status_code, 400, repr(body)
                )
            self.assertEqual(
                self.guest.post(
                    self.url + "?folder=Other", json={"password": "fixture-password"}
                ).status_code,
                400,
            )
            verify.assert_not_called()
        self.assertEqual(self.unlock(password=" fixture-password ").status_code, 401)

    def test_public_gate_still_requires_csrf_same_origin_and_rate_limit(self):
        raw = FlaskClient(self.app)
        self.assertEqual(
            raw.post(self.url, json={"password": "fixture-password"}).status_code, 403
        )
        self.assertEqual(
            self.guest.post(
                self.url,
                json={"password": "fixture-password"},
                headers={"Origin": "https://outside.invalid"},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.guest.post(
                self.url,
                json={"password": "fixture-password"},
                headers={"X-CSRF-Token": "wrong"},
            ).status_code,
            403,
        )
        with patch.object(
            self.service, "verify_challenges", return_value=False
        ) as verifier:
            for _ in range(20):
                self.assertEqual(self.unlock().status_code, 403)
            response = self.unlock()
            self.assertEqual(response.status_code, 429)
            self.assertEqual(verifier.call_count, 20)
        self.assertIn("X-Request-ID", response.headers)

    def test_account_without_membership_uses_gate_without_acquiring_a_grant(self):
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        self.assertFalse(fixture.project_member(2, "Fixture"))
        response = member.get("/editor/Fixture/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/access", response.location)
        self.assertEqual(member.get(response.location).status_code, 200)
        self.assertEqual(self.unlock(member).status_code, 200)
        self.assertEqual(
            member.get(fixture.file_catalog_url("Fixture")).status_code, 200
        )
        self.assertFalse(fixture.project_member(2, "Fixture"))
        with member.session_transaction() as session:
            self.assertEqual(session["user_id"], 2)
        self.assertEqual(member.get(fixture.tasks_url("Fixture")).status_code, 200)

    def test_closed_passwordless_unknown_and_unicode_credentials(self):
        self.assertEqual(
            self.guest.post(
                "/api/v1/projects/missing/guest-session", json={"password": "anything"}
            ).status_code,
            404,
        )
        self.assertEqual(self.guest.get("/editor/missing/access").status_code, 404)
        fixture.set_guest_policy("Fixture", allow_guest_edit=False)
        with patch.object(self.service, "verify_challenges") as verify:
            self.assertEqual(self.unlock().status_code, 403)
            verify.assert_not_called()
        fixture.set_guest_policy("Fixture", password="", allow_guest_edit=True)
        self.assertEqual(self.unlock().status_code, 403)
        self.assertEqual(self.guest.get("/editor/Fixture/access").status_code, 200)
        self.assertEqual(
            self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 200
        )
        fixture.set_guest_policy("Fixture", password="日本語のパスワード żółć 日本語")
        self.assertEqual(self.unlock(password="日本語のパスワード żółć 日本語").status_code, 200)

    def test_openapi_describes_real_success_validation_and_csrf_failures(self):
        from jsonschema import Draft202012Validator

        schemas = json.loads(
            (fixture.ROOT / "schemas/guest-entry.openapi.json").read_text(
                encoding="utf-8"
            )
        )["components"]["schemas"]
        for schema in schemas.values():
            Draft202012Validator.check_schema(schema)
        Draft202012Validator(schemas["Unlock"]).validate(
            {"password": "fixture-password", "challenge_tokens": {}}
        )
        Draft202012Validator(schemas["Unlocked"]).validate(self.unlock().json)
        for result in [
            self.unlock(password="wrong"),
            self.guest.post(self.url, json={}),
            self.guest.post(
                self.url,
                json={"password": "fixture-password"},
                headers={"X-CSRF-Token": ""},
            ),
        ]:
            self.assertGreaterEqual(result.status_code, 400)
            Draft202012Validator(schemas["Failure"]).validate(result.json)

    def test_existing_guest_socket_loses_delivery_after_rotation(self):
        self.assertEqual(self.unlock().status_code, 200)
        socket = self.runtime.socketio.test_client(
            self.app, flask_test_client=self.guest
        )
        self.addCleanup(socket.disconnect)
        socket.emit("presence.v1.join", {"project_id": self.project})
        socket.get_received()
        self.runtime.presence.emit(
            "probe", {"synthetic": True}, project_id=self.project, guests=True
        )
        self.assertIn("probe", [row["name"] for row in socket.get_received()])
        fixture.set_guest_policy("Fixture", password="new-fixture-password")
        self.runtime.presence.emit(
            "probe", {"synthetic": True}, project_id=self.project, guests=True
        )
        self.assertNotIn("probe", [row["name"] for row in socket.get_received()])


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
