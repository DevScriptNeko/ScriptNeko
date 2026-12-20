"""Real file catalogue/lookup, filesystem policy, current ACL and read snapshots."""
from fixture_data import fixture_project_id
from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import time
from unittest.mock import patch
from itsdangerous.timed import TimestampSigner
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.adapters.persistence.file_catalog import FileCatalogRepository
from scriptneko.adapters.project_sources import project_files


class Scenarios:
    def setUp(self):
        # Catalogue/ACL scenarios never test cookie age. The original Linux
        # verifier rejected a cookie signed ~0.93s ahead of observation UTC.
        # Fix only the test signer instant; actual access/revocation and
        # session clocks, plus dedicated cookie-age suites, remain unchanged.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.runtime.projects.assign(1, self.project, 2)
        self.url = fixture.file_catalog_url("Fixture")
        self.root = self.runtime.paths.projects / "Fixture"
        self.runtime.editing.import_units(
            Actor(1),
            *FixtureData(self.runtime.paths.database).document("Fixture", "nested/Bob's.json"),
            [
                {"unit_id": "54.660", "source_text": "Hot", "target_text": "Gorąco"},
                {"unit_id": "equal", "source_text": "Same", "target_text": "Same"},
                {"unit_id": "empty", "source_text": "Empty", "target_text": ""},
            ],
        )
        self.entry = self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]
        self.location = (
            f"/api/v1/projects/{self.project}/entries/{self.entry['id']}/location"
        )

    def write(self, name, content="{}"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def rows(self):
        response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 200, response.json)
        return {row["file_key"]: row for row in response.json["files"]}

    def test_disk_database_counts_status_assignment_attachment_and_no_write(self):
        for name in [
            "unsynced.JSON",
            "nested/Bob's.json",
            "output/ignored.json",
            "output2/ignored.json",
            ".git/ignored.json",
            "msg/ignored.json",
            "__pycache__/ignored.json",
            "unknown.txt",
        ]:
            self.write(name)
        unsynced = fixture.data().document('Fixture', 'unsynced.JSON')[1]
        with fixture.data().connection() as conn:
            conn.execute(
                "INSERT INTO translator_editor_file_status(document_id,status,pipeline_status) VALUES (?,'complete','approved')",
                (self.entry['document_id'],),
            )
            conn.execute(
                "INSERT INTO translator_file_assignments(document_id,user_id,assigned_by) VALUES (?,2,1)",
                (unsynced,),
            )
            conn.execute(
                "INSERT INTO translator_editor_attachments(entry_id,document_id,filename) VALUES (?,?,'x.png')",
                (self.entry["id"], self.entry["document_id"]),
            )
            conn.commit()
            before = list(conn.iterdump())
        rows = self.rows()
        self.assertEqual(set(rows), {"unsynced.JSON", "nested/Bob's.json"})
        self.assertEqual(
            rows["nested/Bob's.json"],
            {
                "file_key": "nested/Bob's.json",
                "document_id": self.entry["document_id"],
                "workflow_revision": 0,
                "entry_count": 3,
                "translated_count": 1,
                "synced": True,
                "missing": False,
                "status": "complete",
                "pipeline_status": "approved",
                "assigned_to": None,
                "has_attachment": True,
            },
        )
        self.assertEqual(
            rows["unsynced.JSON"]["assigned_to"],
            {"user_id": 2, "username": "fixture-member"},
        )
        self.assertFalse(rows["unsynced.JSON"]["synced"])
        with fixture.data().connection() as conn:
            self.assertEqual(list(conn.iterdump()), before)
        self.assertEqual((self.root / "unsynced.JSON").read_text(), "{}")

    def test_missing_files_no_recipes_and_unknown_metadata_are_preserved(self):
        rows = self.rows()
        self.assertTrue(rows["nested/Bob's.json"]["missing"])
        self.write("found.json")
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"templates": [], "private_plugin_setting": "hidden"}
        )
        rows = self.rows()
        self.assertEqual(list(rows), ["nested/Bob's.json"])
        self.assertNotIn("hidden", self.admin.get(self.url).get_data(as_text=True))
        FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"templates": ["fixture"]})
        self.assertIn("found.json", self.rows())

    def test_metadata_and_extensions_do_not_parse_sources(self):
        self.write("bad.JSON", "not json")
        self.write("prompt.txt", "secret prompt")
        self.write("glossary.csv", "secret glossary")
        with patch.object(
            self.runtime.templates.get_template("fixture"),
            "extract_texts",
            side_effect=AssertionError("must not parse"),
        ):
            self.assertIn("bad.JSON", self.rows())
        from types import SimpleNamespace

        names = project_files(
            self.runtime.paths.projects, "Fixture", [SimpleNamespace(file_extension="")]
        )
        self.assertNotIn("prompt.txt", names)
        self.assertNotIn("glossary.csv", names)
        self.assertEqual(names, ["bad.JSON"])

    def test_lookup_is_scoped_and_works_without_disk(self):
        expected = {
            "success": True,
            "project_id": self.project,
            "document_id": self.entry["document_id"],
            "entry_id": self.entry["id"],
            "file_key": "nested/Bob's.json",
            "unit_id": self.entry["unit_id"],
        }
        self.assertEqual(self.member.get(self.location).json, expected)
        other = self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})[
            "id"
        ]
        self.assertEqual(
            self.admin.get(self.location.replace(self.project, other)).status_code, 404
        )
        self.assertEqual(
            self.admin.get(
                f"/api/v1/projects/{self.project}/entries/99999/location"
            ).status_code,
            404,
        )

    def test_authority_rechecked_after_scan_and_no_lock_while_scanning(self):
        def scan(project):
            def revoke():
                self.runtime.projects.assign(1, self.project, 2, remove=True)

            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(revoke).result(timeout=5)
            return ["secret.json"]

        with patch.object(self.runtime.file_catalog.sources, "scan", side_effect=scan):
            response = self.member.get(self.url)
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("secret.json", response.get_data(as_text=True))
        with patch.object(
            self.runtime.file_catalog.sources,
            "scan",
            side_effect=AssertionError("unauthorized scan"),
        ):
            self.assertEqual(self.member.get(self.url).status_code, 403)
        self.assertEqual(self.member.get(self.location).status_code, 403)

    def test_recipe_change_during_scan_conflicts_and_retirement_is_not_found(self):
        def changed(project):
            FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"templates": []})
            return ["old.json"]

        with patch.object(
            self.runtime.file_catalog.sources, "scan", side_effect=changed
        ):
            self.assertEqual(self.admin.get(self.url).status_code, 409)

        def retired(project):
            self.admin.delete(
                "/api/v1/projects/" + self.project, json={"delete_folder": False}
            )
            return []

        with patch.object(
            self.runtime.file_catalog.sources, "scan", side_effect=retired
        ):
            self.assertEqual(self.admin.get(self.url).status_code, 404)

    def test_guest_password_rotation_and_disable(self):
        fixture.set_guest_policy("Fixture", allow_guest_edit=True)
        fixture.set_guest_policy("Fixture", password="test-fixture-password")
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        self.assertEqual(
            self.guest.post(
                fixture.guest_entry_url(), json={"password": "test-fixture-password"}
            ).status_code,
            200,
        )
        self.assertEqual(self.guest.get(self.url).status_code, 200)
        self.assertEqual(self.guest.get(self.location).status_code, 200)
        scan = self.runtime.file_catalog.sources.scan

        def rotate(project):
            result = scan(project)
            fixture.set_guest_policy("Fixture", password="changed-password")
            return result

        with patch.object(
            self.runtime.file_catalog.sources, "scan", side_effect=rotate
        ):
            self.assertEqual(self.guest.get(self.url).status_code, 401)
        self.assertEqual(self.guest.get(self.location).status_code, 401)
        fixture.set_guest_policy("Fixture", password="")
        self.assertEqual(self.app.test_client().get(self.url).status_code, 200)
        fixture.set_guest_policy("Fixture", allow_guest_edit=False)
        self.assertEqual(self.guest.get(self.url).status_code, 401)

    def test_disk_and_database_errors_are_sanitized(self):
        with patch(
            "scriptneko.adapters.project_sources.os.walk",
            side_effect=PermissionError("private path"),
        ):
            response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private path", response.get_data(as_text=True))
        with patch.object(
            FileCatalogRepository,
            "files",
            side_effect=sqlite3.OperationalError("private db"),
        ):
            response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private db", response.get_data(as_text=True))
        # Refuse a matching linked file, never expose its target or partial results.
        self.write("linked.json")
        from scriptneko.paths import within

        def denied(root, *names):
            if names == ("linked.json",):
                raise ValueError("private linked target")
            return within(root, *names)

        with patch("scriptneko.adapters.project_sources.within", side_effect=denied):
            self.assertEqual(self.admin.get(self.url).status_code, 503)

    def test_validation_disabled_account_and_old_routes(self):
        for url in [
            self.url + "?folder=Other",
            self.location + "?id=1",
            f"/api/v1/projects/{self.project}/entries/{1 << 64}/location",
        ]:
            self.assertEqual(self.admin.get(url).status_code, 400)
        for actor in [Actor(True), Actor(1 << 64), Actor(1, guest_stamp="\ud800")]:
            with self.assertRaises(EditError):
                self.runtime.file_catalog.list(actor, self.project)
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=2")
            conn.commit()
        with self.assertRaises(EditError) as error:
            self.runtime.file_catalog.locate(Actor(2), self.project, self.entry["id"])
        self.assertEqual(error.exception.code, "forbidden")
        for url in [
            "/editor/Fixture/api/files",
            f"/editor/Fixture/api/entry/{self.entry['id']}",
        ]:
            self.assertEqual(self.admin.get(url).status_code, 404)

    def test_schema_matches_real_reads_and_errors(self):
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/file-catalog.openapi.json"
            ).read_text(encoding="utf-8")
        )
        for value, name in [
            (self.admin.get(self.url).json, "Files"),
            (self.admin.get(self.location).json, "Location"),
            (self.admin.get(self.url + "?unknown=1").json, "Error"),
        ]:
            definition = schema["components"]["schemas"][name] | {
                "components": schema["components"]
            }
            Draft202012Validator.check_schema(definition)
            Draft202012Validator(definition).validate(value)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
