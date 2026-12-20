"""Independent capability-boundary regressions on disposable applications."""

import base64
from copy import deepcopy
from unittest.mock import patch

import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.guest_entry import guest_grant_key


class SecurityReviewTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.admin, self.guest = self.app.test_client(), self.app.test_client()
        fixture.authenticate(self.admin)
        self.project = fixture.project_id()
        fixture.set_guest_policy("Fixture", allow_guest_edit=False, password="")
        self.link_url = f"/api/v1/projects/{self.project}/guest-link"

    def create(self, **transport):
        revision = self.admin.get(self.link_url).json["revision"]
        return self.admin.post(self.link_url, json={
            "revision": revision, "expires_in_days": 7,
        }, **transport)

    def test_remote_http_issuance_cannot_send_a_capability_or_change_policy(self):
        before = self.admin.get(self.link_url).json
        with patch.object(self.runtime.guest_link, "create", wraps=self.runtime.guest_link.create) as create:
            response = self.create(environ_overrides={"REMOTE_ADDR": "203.0.113.15"})
        self.assertEqual(response.status_code, 403, response.json)
        self.assertEqual(response.json["code"], "secure_transport_required")
        self.assertNotIn("token", response.json)
        create.assert_not_called()
        self.assertEqual(self.admin.get(self.link_url).json, before)

    def test_forwarded_https_claim_does_not_enable_plaintext_issuance(self):
        before = self.admin.get(self.link_url).json
        response = self.create(headers={"X-Forwarded-Proto": "https"},
                               environ_overrides={"REMOTE_ADDR": "203.0.113.15"})
        self.assertEqual(response.status_code, 403, response.json)
        self.assertNotIn("token", response.json)
        self.assertEqual(self.admin.get(self.link_url).json, before)

    def test_direct_loopback_and_real_tls_can_issue_256_bit_secret(self):
        for transport in ({}, {"base_url": "https://localhost",
                              "environ_overrides": {"REMOTE_ADDR": "203.0.113.15"}}):
            with self.subTest(transport=transport):
                result = self.create(**transport)
                self.assertEqual(result.status_code, 200, result.json)
                token = result.json["token"]
                self.assertEqual(len(base64.urlsafe_b64decode(token + "=")), 32)
                self.assertIn("no-store", result.headers["Cache-Control"])
                self.assertNotIn(token, result.headers.get("Set-Cookie", ""))

    def test_configured_loopback_proxy_https_can_issue_and_exchange_secure_cookie(self):
        transport = {"headers": {"X-Forwarded-Proto": "https"},
                     "environ_overrides": {"REMOTE_ADDR": "127.0.0.1"}}
        created = self.create(**transport)
        self.assertEqual(created.status_code, 200, created.json)
        result = self.guest.post(fixture.guest_entry_url(), json={"token": created.json["token"]}, **transport)
        self.assertEqual(result.status_code, 200, result.json)
        self.assertIn("Secure", result.headers["Set-Cookie"])
        self.assertIn("HttpOnly", result.headers["Set-Cookie"])

    def test_link_grant_never_uses_legacy_folder_cookie_or_transfers_to_other_project(self):
        created = self.create().json
        self.assertEqual(self.guest.post(fixture.guest_entry_url(), json={"token": created["token"]}).status_code, 200)
        with self.guest.session_transaction() as session:
            grant = session[guest_grant_key(self.project)]
            session["guest_unlocked_Fixture"] = grant
            session["guest_unlocked_" + self.project] = grant
            del session[guest_grant_key(self.project)]
        self.assertEqual(self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401)
        self.assertEqual(self.guest.post(fixture.guest_entry_url(), json={"token": created["token"]}).status_code, 200)
        # Same capability metadata on another project still does not adopt a
        # grant stored under the first project's identity.
        with self.runtime.project_work() as work:
            metadata = deepcopy(work.projects.get(self.project).metadata)
        other = self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})
        fixture.data().patch_project_metadata("Other", {"_guest_link": metadata["_guest_link"]})
        self.assertEqual(self.guest.get(f"/api/v1/projects/{other['id']}/files").status_code, 401)

    def test_logged_in_nonmember_link_does_not_gain_account_admin_or_task_surface(self):
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        created = self.create().json
        self.assertEqual(member.post(fixture.guest_entry_url(), json={"token": created["token"]}).status_code, 200)
        self.assertEqual(member.get(fixture.file_catalog_url("Fixture")).status_code, 200)
        for path in (self.link_url, fixture.guest_access_url("Fixture"),
                     f"/api/v1/projects/{self.project}/tasks",
                     f"/api/v1/projects/{self.project}/translation-attempts",
                     f"/api/v1/projects/{self.project}"):
            with self.subTest(path=path):
                self.assertIn(member.get(path).status_code, (403, 404))
        with member.session_transaction() as session:
            actor = Actor(user_id=2, guest_key="fixture", guest_stamp=session[guest_grant_key(self.project)])
        for surface in ("tasks", "ai", "native", "review", "glossary-write", "import", "bulk", "copy"):
            with self.subTest(surface=surface), self.runtime.edit_work() as work, self.assertRaises(EditError):
                work.edits.authorize(actor, self.project, surface)

    def test_rotation_revokes_existing_link_socket_and_cannot_restore_it_by_switching_policy(self):
        created = self.create().json
        self.assertEqual(self.guest.post(fixture.guest_entry_url(), json={"token": created["token"]}).status_code, 200)
        socket = self.runtime.socketio.test_client(self.app, flask_test_client=self.guest)
        self.addCleanup(lambda: socket.disconnect() if socket.is_connected() else None)
        joined = socket.emit("presence.v1.join", {"project_id": self.project}, callback=True)
        self.assertTrue(joined["success"], joined)
        socket.get_received()
        replacement = self.create().json
        self.assertNotEqual(created["token"], replacement["token"])
        self.runtime.presence.broadcast(self.project, "entry_updated", {"entry_id": 1})
        self.runtime.presence.broadcast(self.project, "attachment_changed", {"entry_id": 1})
        self.runtime.presence.publish(self.project)
        self.assertFalse(socket.get_received())
        self.assertFalse(socket.emit("presence.v1.join", {"project_id": self.project}, callback=True)["success"])
        # Enabling password access revokes the replacement capability; turning
        # it off again cannot revive either link grant already held by a socket.
        fixture.set_guest_policy("Fixture", password="fixture-only-password")
        fixture.set_guest_policy("Fixture", allow_guest_edit=False)
        self.runtime.presence.broadcast(self.project, "entry_updated", {"entry_id": 1})
        self.assertFalse(socket.get_received())
