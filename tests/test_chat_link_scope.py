"""Chat scope regressions for editor-only links and existing account access."""

import json
import time
from unittest.mock import patch
from uuid import uuid4

from itsdangerous.timed import TimestampSigner

import test_plugin_app as fixture
from scriptneko.services.edits import Actor


class ChatLinkScopeTests(fixture.AppTestCase):
    def setUp(self):
        # Capability tests do not exercise cookie expiry. Keep signer timestamps
        # stable when a VM adjusts its wall clock between requests; real session
        # expiry and revocation still run against the application's own clock.
        self.enterContext(patch.object(TimestampSigner, "get_timestamp", return_value=int(time.time())))
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.admin = self.app.test_client()
        self.account = self.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.account, admin=False)
        self.project = fixture.project_id()
        self.base = fixture.chat_url()
        self.link_url = f"/api/v1/projects/{self.project}/guest-link"
        fixture.data().revoke(2, "Fixture")
        fixture.set_guest_policy("Fixture", allow_guest_edit=False, password="")
        fixture.set_project_features("Fixture", allow_chat=True)
        self.assertFalse(fixture.project_member(2, "Fixture"))

    def ok(self, response):
        self.assertEqual(response.status_code, 200, response.json)
        self.assertTrue(response.json["success"], response.json)
        return response.json

    def command(self, **body):
        return dict(body, operation_id=uuid4().hex)

    def assert_account_session(self):
        # Verify both the signed browser identity and its durable registry entry.
        # Never include cookie/token values in an assertion diagnostic.
        with self.account.session_transaction() as credentials:
            self.assertEqual(credentials.get("user_id"), 2)
            user = self.runtime.sessions.current(credentials)
        self.assertIsNotNone(user)
        self.assertEqual(user["id"], 2)

    def issue_and_exchange(self, client):
        revision = self.admin.get(self.link_url).json["revision"]
        token = self.ok(self.admin.post(self.link_url, json={
            "revision": revision, "expires_in_days": 7,
        }))["token"]
        self.ok(client.post(fixture.guest_entry_url(), json={"token": token}))
        # The narrow editor grant is valid; later denials must be for chat.
        self.assertEqual(client.get(fixture.file_catalog_url("Fixture")).status_code, 200)

    def assert_chat_denied(self, path, through_id=0):
        for method, suffix, body in (
            ("get", "/messages", None),
            ("post", "/messages", self.command(body="Blocked synthetic message")),
            ("put", "/read-state", {"through_id": through_id}),
        ):
            with self.subTest(method=method, path=path + suffix):
                self.assert_account_session()
                options = {} if body is None else {"json": body}
                response = getattr(self.account, method)(self.base + path + suffix, **options)
                self.assertEqual(response.status_code, 403, response.json)
                self.assertEqual(response.json["code"], "forbidden", response.json)

    def test_logged_in_link_only_cannot_chat_but_can_edit(self):
        # A valid editor grant must still authorize ordinary translation edits.
        source = self.runtime.paths.projects / "Fixture/a.json"
        source.write_text(json.dumps({"entries": [{"id": "1", "text": "Hello"}]}))
        self.runtime.editing.import_units(
            Actor(1), *fixture.document("Fixture", "a.json"),
            [{"unit_id": "1", "source_text": "Hello", "order": 0}],
        )
        entry = self.runtime.editing.entries(self.project)[0]
        self.issue_and_exchange(self.account)
        self.assertFalse(fixture.project_member(2, "Fixture"))
        self.ok(fixture.patch_entry(self.account, "Fixture", {
            "id": entry["id"], "content": "Allowed synthetic translation",
            "expected_revision": entry["revision"], "operation_id": uuid4().hex,
        }))
        self.assertEqual(fixture.stored_entry(entry["id"])["target_text"],
                         "Allowed synthetic translation")
        self.assert_account_session()
        contacts = self.account.get(self.base + "/contacts")
        self.assertEqual(contacts.status_code, 403, contacts.json)
        self.assertEqual(contacts.json["code"], "forbidden", contacts.json)
        self.assert_chat_denied("/users/1")
        with self.runtime.chat.work() as work:
            self.assertEqual(work.chat.thread("user", 1, 2, 0, 100), [])

    def test_revoked_project_member_cannot_reenter_retained_group_with_link(self):
        fixture.data().grant(2, "Fixture", 1)
        group = self.ok(self.admin.post(self.base + "/groups", json=self.command(
            name="Synthetic review group", member_ids=[2],
        )))["group_id"]
        path = f"/groups/{group}"
        self.ok(self.account.get(self.base + path + "/messages"))
        fixture.data().revoke(2, "Fixture")
        later = self.ok(self.admin.post(self.base + path + "/messages",
                                       json=self.command(body="After project revocation")))["message"]
        with self.runtime.chat.work() as work:
            self.assertIn(2, {row["id"] for row in work.chat.members(group)})
        self.issue_and_exchange(self.account)
        self.assertFalse(fixture.project_member(2, "Fixture"))
        self.assert_account_session()
        contacts = self.account.get(self.base + "/contacts")
        self.assertEqual(contacts.status_code, 403, contacts.json)
        self.assertEqual(contacts.json["code"], "forbidden", contacts.json)
        self.assert_chat_denied(path, through_id=later["id"])
        after = self.ok(self.admin.get(self.base + path + "/messages"))
        self.assertEqual([row["id"] for row in after["messages"]], [later["id"]])

    def test_project_member_and_admin_keep_chat_with_link_grant(self):
        fixture.data().grant(2, "Fixture", 1)
        self.issue_and_exchange(self.account)
        self.ok(self.account.get(self.base + "/contacts"))
        sent = self.ok(self.account.post(self.base + "/users/1/messages",
                                        json=self.command(body="Member message")))["message"]
        history = self.ok(self.admin.get(self.base + "/users/2/messages"))
        self.assertEqual([row["id"] for row in history["messages"]], [sent["id"]])
        self.ok(self.admin.put(self.base + "/users/2/read-state",
                              json={"through_id": sent["id"]}))
        self.ok(self.admin.post(self.base + "/users/2/messages",
                                json=self.command(body="Admin reply")))

    def test_intended_logged_in_open_and_password_guest_chat_remains(self):
        # No editor-only link is issued in this case.
        fixture.set_guest_policy("Fixture", allow_guest_edit=True, password="")
        self.ok(self.account.get(self.base + "/contacts"))
        self.ok(self.account.post(self.base + "/users/1/messages",
                                  json=self.command(body="Open guest message")))
        fixture.set_guest_policy("Fixture", allow_guest_edit=True,
                                 password="synthetic-guest-password")
        self.ok(self.account.post(fixture.guest_entry_url(),
                                  json={"password": "synthetic-guest-password"}))
        self.assertFalse(fixture.project_member(2, "Fixture"))
        self.ok(self.account.get(self.base + "/contacts"))
        history = self.ok(self.account.get(self.base + "/users/1/messages"))
        self.assertEqual(len(history["messages"]), 1)
        self.ok(self.account.post(self.base + "/users/1/messages",
                                  json=self.command(body="Password guest message")))
