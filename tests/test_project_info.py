
from fixture_data import fixture_project_id
from scriptneko.services.guest_entry import guest_grant_key
"""Real local/team sessions, conditional notes and shared metadata transactions."""
from fixture_data import FixtureData

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import sqlite3
from unittest.mock import patch

from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.services.edits import Actor, EditError
from scriptneko.adapters.persistence.project_info import ProjectInfoWork
from scriptneko.adapters.persistence.projects import ProjectsRepository


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.admin, self.member, self.guest = [self.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))["id"]
        self.runtime.projects.assign(1, self.project, 2)
        self.url = fixture.project_info_url("Fixture")

    def write(self, text, revision=None, client=None):
        if revision is None:
            revision = self.admin.get(self.url).json["revision"]
        return (client or self.admin).patch(
            self.url, json={"info_text": text, "revision": revision}
        )

    def test_read_is_side_effect_free_and_patch_preserves_metadata_and_source_files(
        self,
    ):
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture",
            {
                "info_text": " Historical <literal> ",
                "guest_password_hash": "private",
                "custom_plugin_setting": {"nested": True},
                "status": "paused",
            },
        )
        with fixture.data().connection() as conn:
            before = conn.execute(
                "SELECT metadata FROM projects WHERE id=?", (self.project,)
            ).fetchone()[0]
        old_json = (self.runtime.paths.root / "projects.json").read_bytes()
        result = self.member.get(self.url)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["info_text"], " Historical <literal> ")
        self.assertNotIn("private", result.get_data(as_text=True))
        self.assertNotIn("custom_plugin_setting", result.json)
        with fixture.data().connection() as conn:
            self.assertEqual(
                conn.execute(
                    "SELECT metadata FROM projects WHERE id=?", (self.project,)
                ).fetchone()[0],
                before,
            )
        saved = self.write("  Literal <tag>\n日本語  ", result.json["revision"])
        self.assertEqual(saved.status_code, 200, saved.json)
        self.assertEqual(saved.json["info_text"], "Literal <tag>\n日本語")
        metadata = self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture"))
        self.assertEqual(metadata["custom_plugin_setting"], {"nested": True})
        self.assertEqual(
            (metadata["status"], metadata["guest_password_hash"]), ("paused", "private")
        )
        self.assertEqual(
            (self.runtime.paths.root / "projects.json").read_bytes(), old_json
        )
        self.assertEqual(self.write("").json["info_text"], "")

    def test_conditional_write_retry_conflict_and_explicit_reload(self):
        original = self.admin.get(self.url).json
        first = self.write("First", original["revision"])
        self.assertEqual(first.status_code, 200)
        self.assertNotEqual(first.json["revision"], original["revision"])
        self.assertEqual(self.write("First", original["revision"]).json, first.json)
        self.assertEqual(self.write("Different", original["revision"]).status_code, 409)
        self.assertEqual(self.write("Second", first.json["revision"]).status_code, 200)
        self.assertEqual(self.write("First", original["revision"]).status_code, 409)
        self.assertEqual(self.member.get(self.url).json["info_text"], "Second")
        current = self.admin.get(self.url).json["revision"]
        self.assertEqual(self.write("Reviewed second edit", current).status_code, 200)

    def test_parallel_different_writes_have_one_winner(self):
        revision = self.admin.get(self.url).json["revision"]

        def write(text):
            try:
                return self.runtime.project_info.update(
                    Actor(1), self.project, {"info_text": text, "revision": revision}
                )
            except EditError as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(write, ["First writer", "Second writer"]))
        self.assertEqual(sum(isinstance(r, dict) for r in results), 1)
        self.assertIn("conflict", results)
        winner = next(r for r in results if isinstance(r, dict))
        self.assertEqual(self.admin.get(self.url).json, winner)

    def test_configuration_and_notes_preserve_each_other_with_overlapping_snapshots(
        self,
    ):
        configuration = f"/api/v1/projects/{self.project}/configuration"
        first = self.admin.get(configuration).json
        notes = self.admin.get(self.url).json
        saved = self.write("Keep info", notes["revision"])
        self.assertEqual(saved.status_code, 200)
        configured = self.admin.patch(
            configuration,
            json={
                "revision": first["revision"],
                "prompt_mode": "custom",
                "prompt": "Keep prompt",
            },
        )
        self.assertEqual(configured.status_code, 409, configured.json)
        self.assertEqual(configured.json['code'], 'conflict')
        current = self.admin.get(configuration).json
        self.assertEqual(current['prompt'], first['prompt'])
        self.assertNotEqual(current['revision'], first['revision'])
        self.assertEqual(self.admin.get(self.url).json, saved.json)
        # Configuration includes the monotonic metadata context clock. Review
        # its current snapshot explicitly before retrying the desired change.
        configured = self.admin.patch(
            configuration,
            json={
                'revision': current['revision'],
                'prompt_mode': 'custom',
                'prompt': 'Keep prompt',
            },
        )
        self.assertEqual(configured.status_code, 200, configured.json)
        self.assertEqual(
            self.admin.get(self.url).json["revision"], saved.json["revision"]
        )
        saved = self.write("Later info", saved.json["revision"])
        self.assertEqual(saved.status_code, 200)
        self.assertNotEqual(
            self.admin.get(configuration).json["revision"], configured.json["revision"]
        )
        self.assertEqual(self.admin.get(configuration).json["prompt"], "Keep prompt")
        self.assertEqual(self.admin.get(self.url).json["info_text"], "Later info")

    def test_patch_and_commit_failure_rollback_preserving_revision(self):
        before = self.write("Preserved").json
        original = ProjectsRepository.patch

        def fail(repo, *args, **kwargs):
            original(repo, *args, **kwargs)
            raise sqlite3.OperationalError("PRIVATE database location")

        for owner, name, behavior in [
            (ProjectsRepository, "patch", fail),
            (
                ProjectInfoWork,
                "commit",
                sqlite3.OperationalError("PRIVATE database location"),
            ),
        ]:
            with patch.object(owner, name, side_effect=behavior, autospec=True):
                result = self.write("Lost", before["revision"])
                self.assertEqual(result.status_code, 503)
                self.assertNotIn("PRIVATE", result.get_data(as_text=True))
            self.assertEqual(self.admin.get(self.url).json, before)
        self.assertEqual(self.write("Retry", before["revision"]).status_code, 200)

    def test_guest_password_rotation_revocation_and_read_only_policy(self):
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"allow_guest_edit": True, "guest_password_hash": "first"}
        )
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        with self.guest.session_transaction() as session:
            session[guest_grant_key(fixture.project_id('Fixture'))] = fixture.password_guest_stamp('Fixture')
        self.assertEqual(self.guest.get(self.url).status_code, 200)
        self.assertIn(self.write("Blocked", client=self.guest).status_code, (401, 403))
        FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"guest_password_hash": "second"})
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"guest_password_hash": "", "allow_guest_edit": False}
        )
        self.assertEqual(self.guest.get(self.url).status_code, 401)

    def test_current_member_and_admin_authority_applies_to_retry_and_service(self):
        saved = self.write("Admin note").json
        self.assertEqual(self.member.get(self.url).status_code, 200)
        self.assertEqual(
            self.write("Admin note", saved["revision"], self.member).status_code, 403
        )
        self.runtime.projects.assign(1, self.project, 2, remove=True)
        self.assertEqual(self.member.get(self.url).status_code, 403)
        with self.assertRaises(EditError):
            self.runtime.project_info.read(Actor(2), self.project)
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET role='translator' WHERE id=1")
        with self.assertRaises(EditError):
            self.runtime.project_info.update(
                Actor(1),
                self.project,
                {"info_text": "Admin note", "revision": saved["revision"]},
            )
        with fixture.data().connection() as conn:
            conn.execute("UPDATE translator_users SET is_active=0 WHERE id=1")
        with self.assertRaises(EditError):
            self.runtime.project_info.read(Actor(1), self.project)

    def test_validation_csrf_origin_retirement_and_old_routes(self):
        revision = self.admin.get(self.url).json["revision"]
        for text in (None, True, 1, [], {}, "x" * 1_000_001, "\ud800"):
            self.assertEqual(self.write(text, revision).status_code, 400)
        for body in (
            None,
            [],
            {},
            {"info_text": "x"},
            {"revision": revision},
            {"info_text": "x", "revision": "bad"},
            {"info_text": "x", "revision": revision, "folder": "Other"},
        ):
            self.assertEqual(self.admin.patch(self.url, json=body).status_code, 400)
        for headers in (
            {"X-CSRF-Token": "wrong"},
            {"Origin": "https://foreign.invalid"},
        ):
            self.assertEqual(
                self.admin.patch(
                    self.url,
                    json={"info_text": "x", "revision": revision},
                    headers=headers,
                ).status_code,
                403,
            )
        for method in ("GET", "POST"):
            self.assertEqual(
                self.admin.open(
                    "/editor/Fixture/api/project_info", method=method, json={}
                ).status_code,
                404,
            )
        self.assertEqual(
            self.admin.get("/api/v1/projects/missing/info").status_code, 404
        )
        self.assertEqual(
            self.admin.delete(
                f"/api/v1/projects/{self.project}", json={"delete_folder": False}
            ).status_code,
            204,
        )
        self.assertEqual(self.admin.get(self.url).status_code, 404)
        self.assertEqual(self.write("Gone", revision).status_code, 404)

    def test_public_schema_matches_routes_request_success_and_error(self):
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/project-info.openapi.json"
            ).read_text()
        )
        before = self.admin.get(self.url).json
        body = {"info_text": "Schema", "revision": before["revision"]}
        for name, value in [
            ("Info", before),
            ("Update", body),
            ("Info", self.admin.patch(self.url, json=body).json),
            ("Error", self.member.patch(self.url, json=body).json),
        ]:
            validator = schema["components"]["schemas"][name] | {
                "components": schema["components"]
            }
            Draft202012Validator.check_schema(validator)
            Draft202012Validator(validator).validate(value)
        actual = {}
        for rule in self.app.url_map.iter_rules():
            path = re.sub(r"<(?:[^:<>]+:)?([^<>]+)>", r"{\1}", rule.rule)
            actual.setdefault(path, set()).update(m.lower() for m in rule.methods)
        for path, methods in schema["paths"].items():
            self.assertTrue(set(methods) - {"parameters"} <= actual.get(path, set()))


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
