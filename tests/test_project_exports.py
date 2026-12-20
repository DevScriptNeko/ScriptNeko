"""Actual ZIP bytes, current authority, spool ownership and failure contracts."""
from fixture_data import fixture_project_id
from fixture_data import FixtureData

from io import BytesIO
import json
import time
from tempfile import SpooledTemporaryFile
from unittest.mock import patch
from zipfile import ZipFile
from concurrent.futures import ThreadPoolExecutor
from itsdangerous.timed import TimestampSigner
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.formats import FormatError


class Scenarios:
    def setUp(self):
        # ZIP policy races do not test signer age. Stabilize only this fixture's
        # signer after a proven future-cookie rejection, preserving real
        # authorization, revocation, session and guest-policy clocks.
        self.enterContext(patch.object(TimestampSigner, 'get_timestamp', return_value=int(time.time())))
        self.runtime = fixture.application._get_current_object()
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.runtime.projects.assign(1, self.project, 2)
        self.root = self.runtime.paths.projects / "Fixture"
        self.write(
            "nested/Bob's.json",
            json.dumps({"entries": [{"id": "first", "text": "Source"}]}),
        )
        self.runtime.editing.import_units(
            Actor(1),
            *FixtureData(self.runtime.paths.database).document("Fixture", "nested/Bob's.json"),
            [{"unit_id": "first", "source_text": "Source", "target_text": ""}],
        )
        self.url = fixture.export_url("Fixture")
        self.output = fixture.export_url("Fixture", "output")

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def contents(self, client, url):
        with client.get(url) as response:
            self.assertEqual(
                response.status_code, 200, response.get_data(as_text=False)
            )
            self.assertEqual(response.mimetype, "application/zip")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn("attachment;", response.headers["Content-Disposition"])
            with ZipFile(BytesIO(response.data)) as archive:
                return {name: archive.read(name) for name in archive.namelist()}

    def test_edited_and_output_preserve_distinct_inventory_and_canonical_empty(self):
        self.write("output/nested/Bob's.json", "stale output")
        self.write("output/assets/raw.txt", "Raw companion")
        self.write("output/skip.progress", "private progress")
        self.write("output/retained.done", "Done marker")
        edited = self.contents(self.member, self.url)
        self.assertEqual(set(edited), {"nested/Bob's.json"})
        self.assertEqual(
            json.loads(edited["nested/Bob's.json"])["entries"][0]["text"], ""
        )
        output = self.contents(self.member, self.output)
        self.assertEqual(
            set(output), {"nested/Bob's.json", "assets/raw.txt", "retained.done"}
        )
        self.assertEqual(output["nested/Bob's.json"], edited["nested/Bob's.json"])
        self.assertEqual(output["assets/raw.txt"], b"Raw companion")
        self.assertEqual(
            (self.root / "output/nested/Bob's.json").read_text(), "stale output"
        )

    def test_guest_member_admin_flags_and_output_requires_membership(self):
        self.write("output/raw.txt", "Raw")
        fixture.set_guest_policy("Fixture", allow_guest_edit=True)
        self.assertEqual(self.guest.get(self.url).status_code, 403)
        fixture.set_guest_policy("Fixture", download_allow_user=False, download_allow_guest=True)
        self.contents(self.guest, self.url)
        self.assertEqual(self.member.get(self.url).status_code, 403)
        self.assertEqual(self.guest.get(self.output).status_code, 401)
        self.contents(self.admin, self.output)
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.contents(self.member, self.url)  # signed-in guest follows guest policy
        self.assertEqual(self.member.get(self.output).status_code, 403)
        fixture.set_guest_policy("Fixture", allow_guest_edit=False)
        self.assertEqual(self.member.get(self.url).status_code, 403)

    def test_revoke_while_building_has_no_sqlite_lock_and_closes_spool(self):
        original = self.runtime.project_exports.archive.build
        captured = []

        def build(*args):
            spool = original(*args)
            captured.append(spool)
            with ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(
                    self.runtime.projects.assign, 1, self.project, 2, remove=True
                ).result(timeout=5)
            return spool

        with patch.object(
            self.runtime.project_exports.archive, "build", side_effect=build
        ):
            self.assertEqual(self.member.get(self.url).status_code, 403)
        self.assertTrue(captured[0].closed)

    def test_policy_password_recipe_changes_and_retirement_during_build(self):
        original = self.runtime.project_exports.archive.build
        fixture.set_guest_policy("Fixture", allow_guest_edit=True)
        fixture.set_guest_policy("Fixture", download_allow_user=True, download_allow_guest=True)
        for mutate, client, expected in [
            (
                lambda: fixture.set_guest_policy("Fixture", password="changed-fixture-password"),
                self.guest,
                401,
            ),
            (
                lambda: fixture.set_guest_policy("Fixture", download_allow_user=False, download_allow_guest=False),
                self.member,
                403,
            ),
            (
                lambda: FixtureData(self.runtime.paths.database).patch_project_metadata(
                    "Fixture", {"templates": []}
                ),
                self.admin,
                409,
            ),
        ]:
            captured = []

            def build(*args):
                spool = original(*args)
                captured.append(spool)
                mutate()
                return spool

            with patch.object(
                self.runtime.project_exports.archive, "build", side_effect=build
            ):
                self.assertEqual(client.get(self.url).status_code, expected)
            self.assertTrue(captured[0].closed)
        FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"templates": ["fixture"]})

        def retired(*args):
            spool = original(*args)
            self.assertEqual(
                self.admin.delete(
                    "/api/v1/projects/" + self.project, json={"delete_folder": False}
                ).status_code,
                204,
            )
            return spool

        with patch.object(
            self.runtime.project_exports.archive, "build", side_effect=retired
        ):
            self.assertEqual(self.admin.get(self.url).status_code, 404)

    def test_format_storage_errors_and_empty_export_are_not_partial_zip(self):
        for error, code in [
            (FormatError("source_changed", "private"), 409),
            (PermissionError("private"), 503),
        ]:
            with patch.object(
                self.runtime.edit_exporter, "artifact", side_effect=error
            ):
                response = self.admin.get(self.url)
            self.assertEqual(response.status_code, code)
            self.assertEqual(response.mimetype, "application/json")
            self.assertNotIn("private", response.get_data(as_text=True))
        self.assertEqual(self.admin.get(self.output).status_code, 404)
        self.write("output/only.progress", "ignored")
        self.assertEqual(self.admin.get(self.output).status_code, 404)

    def test_limits_spool_rollover_and_cleanup_on_response_and_error(self):
        builder = self.runtime.project_exports.archive
        self.write("output/a.txt", "abcdef")
        created = []

        def spool(**kwargs):
            result = SpooledTemporaryFile(**(kwargs | {"max_size": 1}))
            created.append(result)
            return result

        with patch(
            "scriptneko.adapters.export_archive.SpooledTemporaryFile", side_effect=spool
        ):
            response = self.admin.get(self.output)
            self.assertEqual(response.status_code, 200)
            self.assertTrue(created[-1]._rolled)
            response.get_data()
            response.close()
            self.assertTrue(created[-1].closed)
            for attr, value in [
                ("max_files", 0),
                ("max_file_bytes", 2),
                ("max_bytes", 2),
            ]:
                with patch.object(builder, attr, value):
                    self.assertEqual(self.admin.get(self.output).status_code, 413)
                self.assertTrue(created[-1].closed)
            with patch.object(builder, "max_bytes", 2):
                self.assertEqual(self.admin.get(self.url).status_code, 413)
            self.assertTrue(created[-1].closed)

    def test_scope_invalid_input_and_removed_routes(self):
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        for url in [
            self.url + "?folder=Other",
            self.url.replace("/edited", "/unknown"),
        ]:
            self.assertEqual(self.admin.get(url).status_code, 400)
        for actor in [Actor(True), Actor(1 << 64), Actor(1, guest_key="\ud800")]:
            with self.assertRaises(EditError):
                self.runtime.project_exports.build(actor, self.project, "edited")
        for url in [
            "/editor/Fixture/api/download_edited",
            "/project/download_output/Fixture",
        ]:
            self.assertEqual(self.admin.get(url).status_code, 404)
        other = self.runtime.projects.create(1, {"folder": "Other", "name": "Other"})[
            "id"
        ]
        self.assertEqual(
            self.member.get(self.url.replace(self.project, other)).status_code, 403
        )

    def test_raw_file_change_during_copy_and_unavailable_temp_storage(self):
        from pathlib import Path
        from types import SimpleNamespace

        self.write("output/raw.txt", "Original raw bytes")
        real_stat = Path.stat
        raw = self.root / "output/raw.txt"

        # The open descriptor retains its original stat; final path check sees
        # a replacement, as it would after another process atomically rewrites it.
        def replaced(path, *args, **kwargs):
            value = real_stat(path, *args, **kwargs)
            if path == raw:
                return SimpleNamespace(
                    st_size=value.st_size,
                    st_mtime_ns=value.st_mtime_ns + 1,
                    st_ino=value.st_ino,
                    st_mode=value.st_mode,
                )
            return value

        with patch.object(Path, "stat", replaced):
            self.assertEqual(self.admin.get(self.output).status_code, 409)
        with patch(
            "scriptneko.adapters.export_archive.SpooledTemporaryFile",
            side_effect=OSError("private temp"),
        ):
            response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private", response.get_data(as_text=True))

    def test_openapi_errors_and_delivery_failure_close_spool(self):
        from pathlib import Path
        from jsonschema import Draft202012Validator

        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/project-exports.openapi.json"
            ).read_text(encoding="utf-8")
        )
        definition = schema["components"]["schemas"]["Error"]
        Draft202012Validator.check_schema(definition)
        Draft202012Validator(definition).validate(
            self.admin.get(self.url + "?invalid=1").json
        )
        original = self.runtime.project_exports.archive.build
        captured = []

        def build(*args):
            spool = original(*args)
            captured.append(spool)
            return spool

        with (
            patch.object(
                self.runtime.project_exports.archive, "build", side_effect=build
            ),
            patch(
                "scriptneko.adapters.http.project_exports.send_file",
                side_effect=OSError("delivery failed"),
            ),
        ):
            with self.assertRaises(OSError):
                self.admin.get(self.url)
        self.assertTrue(captured[0].closed)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
