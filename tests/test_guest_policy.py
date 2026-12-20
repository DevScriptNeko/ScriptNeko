"""Guest/download policy CAS, atomic password updates and current authority."""
from fixture_data import fixture_project_id

from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from werkzeug.security import check_password_hash
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.adapters.persistence.projects import ProjectsRepository


class Scenarios:
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.url = fixture.guest_access_url("Fixture")

    def body(self, **changes):
        result = self.admin.get(self.url)
        self.assertEqual(result.status_code, 200)
        return {
            key: result.json[key]
            for key in (
                "revision",
                "allow_guest_edit",
                "download_allow_user",
                "download_allow_guest",
            )
        } | changes

    def metadata(self):
        return self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture"))

    def test_password_and_flags_are_atomic_preserve_metadata_and_clear(self):
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"plugin_data": {"literal": "keep"}, "info_text": "keep notes"}
        )
        body = self.body(
            password="  first password  ",
            download_allow_guest=True,
            download_allow_user=False,
        )
        result = self.admin.patch(self.url, json=body)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(result.json["allow_guest_edit"])
        self.assertTrue(result.json["has_password"])
        metadata = self.metadata()
        self.assertTrue(
            check_password_hash(metadata["guest_password_hash"], "  first password  ")
        )
        self.assertEqual(metadata["plugin_data"], {"literal": "keep"})
        self.assertEqual(metadata["info_text"], "keep notes")
        self.assertNotIn("guest_password_hash", result.json)
        self.assertNotIn("first password", result.get_data(as_text=True))
        clear = self.admin.patch(self.url, json=self.body(password=""))
        self.assertFalse(clear.json["has_password"])
        self.assertTrue(clear.json["allow_guest_edit"])
        self.assertNotIn("guest_password_hash", self.metadata())

    def test_lost_ack_retry_does_not_rotate_password_again(self):
        body = self.body(password="repeat password", download_allow_guest=True)
        result = self.admin.patch(self.url, json=body)
        encoded = self.metadata()["guest_password_hash"]
        self.assertEqual(
            self.guest.post(
                fixture.guest_entry_url(), json={"password": "repeat password"}
            ).status_code,
            200,
        )
        self.assertEqual(self.admin.patch(self.url, json=body).json, result.json)
        self.assertEqual(self.metadata()["guest_password_hash"], encoded)
        self.assertEqual(
            self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 200
        )

    def test_concurrent_admin_conflict_retains_newer_policy(self):
        before = self.body(download_allow_guest=True)
        fixture.patch_guest_policy(self.admin, "Fixture", allow_guest_edit=True)
        response = self.admin.patch(self.url, json=before)
        self.assertEqual(response.status_code, 409)
        self.assertFalse(self.metadata().get("download_allow_guest", False))
        self.assertTrue(self.metadata()["allow_guest_edit"])
        self.assertEqual(
            self.admin.patch(
                self.url, json=self.body(download_allow_guest=True)
            ).status_code,
            200,
        )

    def test_hashing_holds_no_database_lock_and_rechecks_state(self):
        original = self.runtime.guest_access.hash_password

        def hash_password(value):
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(
                    FixtureData(self.runtime.paths.database).patch_project_metadata,
                    "Fixture",
                    {"download_allow_guest": True},
                ).result(timeout=5)
            return original(value)

        body = self.body(password="concurrent password")
        with patch.object(
            self.runtime.guest_access, "hash_password", side_effect=hash_password
        ):
            self.assertEqual(self.admin.patch(self.url, json=body).status_code, 409)
        self.assertNotIn("guest_password_hash", self.metadata())

    def test_demotion_during_hashing_denies_commit(self):
        original = self.runtime.guest_access.hash_password

        def hash_password(value):
            result = original(value)
            with fixture.data().connection() as conn:
                conn.execute("UPDATE translator_users SET role='translator' WHERE id=1")
                conn.commit()
            return result

        body = self.body(password="blocked password")
        with patch.object(
            self.runtime.guest_access, "hash_password", side_effect=hash_password
        ):
            with self.assertRaises(EditError) as error:
                self.runtime.guest_access.update(Actor(1), self.project, body)
        self.assertEqual(error.exception.code, "forbidden")
        self.assertNotIn("guest_password_hash", self.metadata())

    def test_patch_failure_rolls_back_flags_and_hash(self):
        before = self.metadata()
        original = ProjectsRepository.patch

        def fail(repo, *args, **kwargs):
            original(repo, *args, **kwargs)
            import sqlite3

            raise sqlite3.OperationalError("private database")

        body = self.body(password="rollback password", download_allow_guest=True)
        with patch.object(ProjectsRepository, "patch", fail):
            response = self.admin.patch(self.url, json=body)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private", response.get_data(as_text=True))
        self.assertEqual(self.metadata(), before)

    def test_validation_csrf_scope_and_removed_routes(self):
        before = self.body()
        for body in [
            None,
            [],
            before | {"allow_guest_edit": "false"},
            before | {"password": None},
            before | {"password": "x" * 1025},
            before | {"password": "\ud800"},
            before | {"unknown": True},
            before | {"revision": "bad"},
            {"revision": before["revision"]},
        ]:
            self.assertEqual(self.admin.patch(self.url, json=body).status_code, 400)
        self.assertEqual(self.admin.get(self.url + "?folder=Other").status_code, 400)
        self.assertEqual(self.member.get(self.url).status_code, 403)
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        self.assertEqual(
            self.admin.patch(
                self.url, json=before, headers={"X-CSRF-Token": "wrong"}
            ).status_code,
            403,
        )
        for suffix in ("guest_edit", "guest_password", "download_access"):
            for method in ("GET", "POST"):
                self.assertEqual(
                    self.admin.open(
                        "/editor/Fixture/api/" + suffix, method=method, json={}
                    ).status_code,
                    404,
                )

    def test_rotation_disable_and_flags_apply_to_current_guest_session(self):
        fixture.patch_guest_policy(
            self.admin, "Fixture", password="first-fixture-password", download_allow_guest=True
        )
        self.guest.post(fixture.guest_entry_url(), json={"password": "first-fixture-password"})
        self.assertEqual(
            self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 200
        )
        fixture.patch_guest_policy(self.admin, "Fixture", password="second-fixture-password")
        self.assertEqual(
            self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401
        )

        self.guest.post(fixture.guest_entry_url(), json={"password": "second-fixture-password"})
        fixture.patch_guest_policy(self.admin, "Fixture", download_allow_guest=False)
        self.assertEqual(self.guest.get(fixture.export_url("Fixture")).status_code, 403)
        fixture.patch_guest_policy(self.admin, "Fixture", allow_guest_edit=False)
        self.assertEqual(
            self.guest.get(fixture.file_catalog_url("Fixture")).status_code, 401
        )

    def test_openapi_matches_real_policy_patch_and_csrf_errors(self):
        import json
        from pathlib import Path
        from jsonschema import Draft202012Validator

        schemas = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/guest-access.openapi.json"
            ).read_text(encoding="utf-8")
        )["components"]["schemas"]
        body = self.body()
        for value, name in [
            (self.admin.get(self.url).json, "Policy"),
            (body, "UpdatePolicy"),
            (self.admin.patch(self.url, json={}).json, "Error"),
            (
                self.admin.patch(
                    self.url, json=body, headers={"X-CSRF-Token": "wrong"}
                ).json,
                "Error",
            ),
        ]:
            Draft202012Validator.check_schema(schemas[name])
            Draft202012Validator(schemas[name]).validate(value)
        with self.assertRaises(EditError):
            self.runtime.guest_access.read(Actor(1), "\ud800")



class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
