"""Shared capability authority on isolated HTML, HTTP and live socket consumers."""

from copy import deepcopy
from hashlib import sha256
import json
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.services.guest_entry import guest_grant_key
from scriptneko.services.guest_policy import (
    guest_authority, link_active, link_stamp, password_stamp,
)


def metadata(deadline=1000):
    return {
        "allow_guest_edit": False,
        "_guest_link": {
            "generation": "a" * 32,
            "token_hash": sha256(b"fixture-only-capability").hexdigest(),
            "expires_at": deadline,
        },
    }


class HelperTests(unittest.TestCase):
    def test_link_is_independent_of_open_flag_and_deadline_is_exclusive(self):
        policy = metadata()
        stamp = link_stamp(policy)
        self.assertEqual(stamp, "link:" + "a" * 32)
        self.assertTrue(link_active(policy, 999.9))
        self.assertEqual(guest_authority("project", policy, stamp, 999.9), "link")
        for now in (1000, 1001):
            self.assertFalse(link_active(policy, now))
            self.assertIsNone(guest_authority("project", policy, stamp, now))

    def test_expired_or_rotated_link_never_falls_back_to_open_access(self):
        policy = metadata() | {"allow_guest_edit": True}
        stamp = link_stamp(policy)
        self.assertIsNone(guest_authority("project", policy, "", 999))
        self.assertIsNone(guest_authority("project", policy, stamp, 1000))
        policy["_guest_link"]["generation"] = "b" * 32
        self.assertIsNone(guest_authority("project", policy, stamp, 999))

    def test_password_stamp_is_project_scoped_and_generation_blocks_aba(self):
        policy = {"allow_guest_edit": True, "guest_password_hash": "fixture-only-hash"}
        stamp = password_stamp("project", policy)
        self.assertEqual(len(stamp), 64)
        self.assertEqual(guest_authority("project", policy, stamp, 1), "password")
        self.assertIsNone(guest_authority("other", policy, stamp, 1))
        self.assertIsNone(guest_authority("project", policy, sha256(b"fixture-only-hash").hexdigest(), 1))
        disabled = policy | {"allow_guest_edit": False, "_guest_policy_generation": "a" * 32}
        restored = disabled | {"allow_guest_edit": True, "_guest_policy_generation": "b" * 32}
        self.assertIsNone(guest_authority("project", disabled, stamp, 1))
        self.assertIsNone(guest_authority("project", restored, stamp, 1))

    def test_explicit_open_mode_requires_no_password_and_no_stored_capability(self):
        self.assertEqual(guest_authority("project", {"allow_guest_edit": True}, "", 1), "open")
        revoked = metadata() | {"allow_guest_edit": True}
        revoked["_guest_link"].update(token_hash=None, expires_at=None)
        self.assertEqual(guest_authority("project", revoked, "", 1), "open")
        for flag in (False, 1, "true", None):
            self.assertIsNone(guest_authority("project", {"allow_guest_edit": flag}, "", 1))

    def test_malformed_records_fail_closed_without_exceptions(self):
        invalid = [None, [], {}, {"generation": "a" * 32},
                   metadata()["_guest_link"] | {"extra": True}]
        for field, values in {
            "generation": (None, True, "A" * 32, "a" * 31, "\ud800"),
            "token_hash": (False, "", "F" * 64, "a" * 63, "\ud800"),
            "expires_at": (None, True, "1000", float("nan"), float("inf"), 10 ** 1000),
        }.items():
            invalid.extend(metadata()["_guest_link"] | {field: value} for value in values)
        for record in invalid:
            policy = {"allow_guest_edit": True, "_guest_link": record}
            with self.subTest(record=record):
                self.assertFalse(link_active(policy, 1))
                self.assertEqual(link_stamp(policy), "")
                self.assertIsNone(guest_authority("project", policy, "", 1))
        for generation in (None, False, "", "bad", "A" * 32):
            policy = {"allow_guest_edit": True, "guest_password_hash": "hash",
                      "_guest_policy_generation": generation}
            self.assertEqual(password_stamp("project", policy), "")
            self.assertIsNone(guest_authority("project", policy, "", 1))
            broken_link = metadata() | {"_guest_policy_generation": generation}
            self.assertFalse(link_active(broken_link, 1))
            self.assertEqual(link_stamp(broken_link), "")
        for now in (True, "100", float("inf"), 10 ** 1000):
            self.assertFalse(link_active(metadata(), now))
        for stamp in (None, False, {}, "\ud800"):
            self.assertIsNone(guest_authority("project", metadata(), stamp, 1))


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = self.runtime.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin, self.guest = self.app.test_client(), self.app.test_client()
        fixture.authenticate(self.admin)
        self.project = fixture.project_id()
        self.deadline = time.time() + 86400
        self.policy = metadata(self.deadline)
        fixture.data().patch_project_metadata("Fixture", self.policy)
        (self.runtime.paths.projects / "Fixture/a.json").write_text(
            json.dumps({"entries": [{"id": "one", "text": "Hello"}]}), encoding="utf-8",
        )
        self.runtime.editing.import_units(
            Actor(1), *fixture.document("Fixture", "a.json"),
            [{"unit_id": "one", "source_text": "Hello", "order": 0}],
        )
        self.entry = self.runtime.editing.entries(self.project)[0]
        with self.guest.session_transaction() as cookie:
            cookie["csrf_token"] = "fixture-csrf-token"
            cookie[guest_grant_key(self.project)] = link_stamp(self.policy)

    def test_link_read_edit_annotations_history_and_scoped_denials(self):
        self.assertEqual(self.guest.get("/editor/Fixture/").status_code, 200)
        self.assertEqual(self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 200)
        saved = self.guest.patch(fixture.entry_edit_url("Fixture", self.entry["id"]), json={
            "changes": {"target_text": "Witaj"}, "expected_revision": 0,
            "operation_id": uuid4().hex,
        })
        self.assertEqual(saved.status_code, 200, saved.json)
        added = self.guest.post(fixture.discussion_url("Fixture", self.entry["id"]), json={
            "text": "Fixture comment", "operation_id": uuid4().hex,
        })
        self.assertEqual(added.status_code, 200, added.json)
        for resource in ("comments", "history"):
            self.assertEqual(self.guest.get(fixture.discussion_url("Fixture", self.entry["id"], resource)).status_code, 200)
        glossary_url = f"/api/v1/projects/{self.project}/glossary"
        glossary = self.guest.get(glossary_url)
        self.assertEqual(glossary.status_code, 200)
        self.assertEqual(self.guest.put(glossary_url, json={
            "revision": glossary.json["revision"], "terms": glossary.json["terms"],
        }).status_code, 401)
        self.assertEqual(self.guest.get(f"/api/v1/projects/{self.project}/tasks").status_code, 401)
        for surface in ("native", "review", "ai", "bulk", "copy", "import", "tasks", "glossary-write"):
            with self.runtime.edit_work() as work, self.assertRaises(EditError):
                work.edits.authorize(Actor(guest_key="fixture", guest_stamp=link_stamp(self.policy)), self.project, surface)

    def test_expiry_revokes_http_html_and_receipt_replay(self):
        url = fixture.entry_edit_url("Fixture", self.entry["id"])
        body = {"changes": {"target_text": "Saved before expiry"}, "expected_revision": 0,
                "operation_id": uuid4().hex}
        self.assertEqual(self.guest.patch(url, json=body).status_code, 200)
        with patch("scriptneko.services.guest_policy._clock", return_value=self.deadline):
            self.assertEqual(self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401)
            self.assertEqual(self.guest.patch(url, json=body).status_code, 401)
            self.assertEqual(self.guest.get("/editor/Fixture/").status_code, 302)
        self.assertEqual(fixture.stored_entry(self.entry["id"])["target_text"], "Saved before expiry")

    def test_rotation_and_revoke_block_current_cookies(self):
        record = deepcopy(self.policy["_guest_link"])
        record["generation"] = "b" * 32
        fixture.data().patch_project_metadata("Fixture", {"_guest_link": record})
        self.assertEqual(self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401)
        with self.guest.session_transaction() as cookie:
            cookie[guest_grant_key(self.project)] = "link:" + "b" * 32
        self.assertEqual(self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 200)
        record.update(generation="c" * 32, token_hash=None, expires_at=None)
        fixture.data().patch_project_metadata("Fixture", {"_guest_link": record})
        self.assertEqual(self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401)

    def test_cookie_grant_is_project_scoped_and_edited_export_needs_explicit_flag(self):
        other = self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})
        other_policy = metadata(self.deadline)
        other_policy["_guest_link"]["generation"] = "d" * 32
        fixture.data().patch_project_metadata("Other", other_policy)
        self.assertEqual(self.guest.get(f"/api/v1/projects/{other['id']}/files").status_code, 401)
        self.assertEqual(self.guest.get(fixture.export_url("Fixture")).status_code, 403)
        fixture.data().patch_project_metadata("Fixture", {"download_allow_guest": True})
        response = self.guest.get(fixture.export_url("Fixture"))
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True) if response.is_json else "")
        response.close()
        with patch("scriptneko.services.guest_policy._clock", return_value=self.deadline):
            self.assertEqual(self.guest.get(fixture.export_url("Fixture")).status_code, 401)

    def test_expiry_revokes_existing_socket_commands_and_delivery(self):
        socket = self.runtime.socketio.test_client(self.app, flask_test_client=self.guest)
        self.addCleanup(lambda: socket.disconnect() if socket.is_connected() else None)
        joined = socket.emit("presence.v1.join", {"project_id": self.project}, callback=True)
        self.assertTrue(joined["success"], joined)
        socket.get_received()
        self.runtime.presence.broadcast(self.project, "entry_updated", {"entry_id": self.entry["id"]})
        self.assertIn("entry_updated", [message["name"] for message in socket.get_received()])
        self.runtime.presence.broadcast(self.project, "task_updated", {"task_id": 123})
        self.runtime.presence.broadcast(self.project, "project_admin_probe", {"private": True})
        self.assertFalse(socket.get_received())
        with patch("scriptneko.services.guest_policy._clock", return_value=self.deadline):
            self.runtime.presence.broadcast(self.project, "entry_updated", {"entry_id": self.entry["id"]})
            self.runtime.presence.broadcast(self.project, "attachment_changed", {"entry_id": self.entry["id"]})
            self.runtime.presence.publish(self.project)
            self.assertFalse(socket.get_received())
            self.assertFalse(socket.emit("presence.v1.join", {"project_id": self.project}, callback=True)["success"])
            selected = socket.emit("presence.v1.select", {
                "project_id": self.project, "subscription_id": joined["subscription_id"],
                "selection_revision": 1, "document_id": self.entry["document_id"],
                "entry_id": self.entry["id"],
            }, callback=True)
            self.assertFalse(selected["success"])

    def test_members_and_admin_keep_account_authority_after_link_expiry(self):
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        fixture.data().grant(2, "Fixture", 1)
        with patch("scriptneko.services.guest_policy._clock", return_value=self.deadline):
            for browser in (member, self.admin):
                self.assertEqual(browser.get(fixture.file_catalog_url("Fixture")).status_code, 200)
                self.assertEqual(browser.get("/editor/Fixture/").status_code, 200)

    def test_landing_always_renders_without_redirect_to_leak_fragment(self):
        for browser in (self.admin, self.guest, self.app.test_client()):
            response = browser.get("/editor/Fixture/access")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("Location", response.headers)
        self.assertEqual(self.guest.get("/editor/Fixture/access?project_id=" + "0" * 32).status_code, 404)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
