"""Guest password grants, revocation and export against a real isolated app."""

from io import BytesIO
import json
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile
from werkzeug.security import check_password_hash
import test_plugin_app as fixture
from scriptneko.services.edits import Actor


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin = self.app.test_client()
        self.guest = self.app.test_client()
        fixture.authenticate(self.admin)
        self.base = "/editor/Fixture/api/"
        path = self.runtime.paths.projects / "Fixture/a.json"
        path.write_text(json.dumps({"entries": [{"id": "1", "text": "Hello"}]}))
        self.runtime.editing.import_units(
            Actor(1),
            *fixture.document("Fixture", "a.json"),
            [{"unit_id": "1", "source_text": "Hello", "order": 0}],
        )
        self.entry = self.runtime.editing.entries(fixture.project_id("Fixture"))[0]["id"]
        self.password("first-fixture-password")

    def password(self, value):
        response = fixture.patch_guest_policy(self.admin, "Fixture", password=value)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["success"])

    def login(self, value="first-fixture-password"):
        return self.guest.post(fixture.guest_entry_url(), json={"password": value})

    def test_real_password_edit_download_and_revocation(self):
        self.assertFalse(self.login("wrong").json["success"])
        self.assertEqual(self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401)
        self.assertTrue(self.login().json["success"])
        saved = fixture.patch_entry(self.guest, 'Fixture', {
                "id": self.entry,
                "content": "Guest edit",
                "expected_revision": 0,
                "operation_id": uuid4().hex,
            })
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(self.guest.get(fixture.export_url("Fixture")).status_code, 403)
        fixture.patch_guest_policy(self.admin, "Fixture", download_allow_user=True, download_allow_guest=True)
        with self.guest.get(fixture.export_url("Fixture")) as response:
            self.assertEqual(response.status_code, 200)
            with ZipFile(BytesIO(response.data)) as archive:
                self.assertIn("Guest edit", archive.read("a.json").decode())
        self.password("second-password")
        self.assertEqual(self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401)
        self.assertFalse(self.login().json["success"])
        self.assertTrue(self.login("second-password").json["success"])
        fixture.patch_guest_policy(self.admin, "Fixture", allow_guest_edit=False)
        self.assertEqual(self.guest.get(fixture.export_url("Fixture")).status_code, 401)
        self.assertEqual(
            fixture.patch_entry(self.guest, 'Fixture', {
                    "id": self.entry,
                    "content": "Blocked",
                    "expected_revision": 1,
                    "operation_id": uuid4().hex,
                }).status_code,
            401,
        )
        self.assertEqual(
            fixture.stored_entry(self.entry)["target_text"], "Guest edit"
        )

    def test_password_change_during_verification_cannot_grant_new_password(self):
        def verify(encoded, supplied):
            result = check_password_hash(encoded, supplied)
            fixture.set_guest_policy("Fixture", password="second-password")
            return result

        with patch.object(self.runtime.guest_entry,"check_password", side_effect=verify):
            self.login()
        self.assertEqual(self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401)

    def test_invalid_login_types_return_validation_error(self):
        for body in (
            [1],
            {"password": ["bad"]},
            {"password": 42},
            {"password": "ok", "challenge_tokens": []},
        ):
            with self.subTest(body=body):
                self.assertEqual(
                    self.guest.post(fixture.guest_entry_url(), json=body).status_code,
                    400,
                )

    def test_grant_is_project_scoped_and_passwordless_access_is_explicit(self):
        self.runtime.projects.create(
            1, {"folder": "Other", "name": "Other", "templates": ["fixture"]}
        )
        fixture.set_guest_policy("Other", password="first-fixture-password")
        fixture.set_guest_policy("Other", allow_guest_edit=True)
        self.assertTrue(self.login().json["success"])
        self.assertEqual(self.guest.get(fixture.file_catalog_url("Other")).status_code, 401)
        self.password("")
        fresh = self.app.test_client()
        self.assertEqual(fresh.get(fixture.file_catalog_url("Fixture")).status_code, 200)
        fixture.patch_guest_policy(self.admin, "Fixture", allow_guest_edit=False)
        self.assertEqual(fresh.get(fixture.file_catalog_url("Fixture")).status_code, 401)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
