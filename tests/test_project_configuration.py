"""Atomic configuration, conditional updates and actual translation consumers."""
from fixture_data import fixture_project_id

from fixture_data import FixtureData

import json
import sqlite3
from uuid import uuid4
from pathlib import Path
from unittest.mock import patch
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = fixture.application._get_current_object()
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.project = self.runtime.projects.get(1, fixture_project_id(self.runtime, "Fixture"))
        self.base = "/api/v1/projects/" + self.project["id"]
        self.url = self.base + "/configuration"
        self.folder = self.runtime.paths.projects / "Fixture"
        (self.folder / "prompt.txt").write_text("Original prompt", encoding="utf-8")
        (self.folder / "glossary.csv").write_text("Hello,Czesc\n", encoding="utf-8")
        (self.folder / "characters.csv").write_text(
            "Alice,Gender: F. Narrator\n", encoding="utf-8"
        )
        (self.folder / "a.json").write_text(
            '{"entries":[{"id":"one","text":"Hello Alice"}]}', encoding="utf-8"
        )
        FixtureData(self.runtime.paths.database).adopt_context('Fixture', self.runtime.paths.projects)

    def write(self, values, revision=None):
        revision = revision or self.client.get(self.url).json["revision"]
        if 'characters' in values:
            stored = self.client.get(self.url).json.get('characters', [])
            canonical = []
            for row in values['characters']:
                if isinstance(row, dict) and set(row) == {'name', 'gender', 'desc'}:
                    previous = next((item for item in stored if item['name'] == row['name']), None)
                    row = row | dict(id=previous['id'] if previous else uuid4().hex,
                                     aliases=[], speakers=[row['name']], external_refs=[])
                canonical.append(row)
            values = values | {'characters': canonical}
        return self.client.patch(self.url, json={"revision": revision} | values)

    def test_seed_adoption_is_atomic_preserves_other_metadata_and_old_files(self):
        before = {
            name: (self.folder / name).read_bytes()
            for name in ("prompt.txt", "characters.csv", "glossary.csv")
        }
        first = self.client.get(self.url).json
        self.assertEqual(first["prompt"], "Original prompt")
        self.assertEqual(
            [{key: row[key] for key in ('name', 'gender', 'desc')} for row in first["characters"]],
            [{"name": "Alice", "gender": "F", "desc": "Narrator"}]
        )
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"status": "paused", "unknown_setting": "Keep"}
        )
        result = self.write(
            {
                "prompt": "New prompt",
                "prompt_mode": "custom",
                "engine": "",
                "glossary": [{"term": "Hello", "trans": "New term"}],
                "characters": [{"name": "Alice", "gender": "M", "desc": "Changed"}],
            }
        )
        self.assertEqual(result.status_code, 200, result.json)
        self.assertNotEqual(first["revision"], result.json["revision"])
        metadata = self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture"))
        self.assertNotIn('template', metadata)
        self.assertEqual(metadata['templates'], ['fixture'])
        self.assertEqual(metadata["status"], "paused")
        self.assertEqual(metadata["unknown_setting"], "Keep")
        self.assertEqual(metadata["engine"], "")
        for name, data in before.items():
            self.assertEqual((self.folder / name).read_bytes(), data)
        (self.folder / "prompt.txt").write_text("External old edit")
        with patch(
            'scriptneko.bootstrap.context_migration.files',
            side_effect=PermissionError("Must not read managed seeds"),
        ):
            self.assertEqual(self.client.get(self.url).json["prompt"], "New prompt")
        self.assertNotIn(
            "_configuration", self.client.get(self.base).get_data(as_text=True)
        )

    def test_commit_failure_rolls_back_whole_bundle_and_leaves_files_unchanged(self):
        before = self.client.get(self.url).json
        with patch.object(
            ProjectsUnitOfWork,
            "commit",
            side_effect=sqlite3.OperationalError("SECRET path"),
        ):
            result = self.write(
                {
                    "prompt": "Not committed",
                    "engine": "",
                    "target_locale": "de",
                    "prompt_mode": "custom",
                }
            )
        self.assertEqual(result.status_code, 503)
        self.assertNotIn("SECRET", result.get_data(as_text=True))
        self.assertEqual(self.client.get(self.url).json, before)
        self.assertEqual(self.runtime.project_catalog.get(fixture_project_id(self.runtime, 'Fixture'))['_configuration']['prompt'], 'Original prompt')
        self.assertEqual((self.folder / "prompt.txt").read_text(), "Original prompt")

    def test_two_editors_conflict_but_identical_retry_returns_current_revision(self):
        base = self.client.get(self.url).json["revision"]
        first = self.write({"prompt": "First writer", "prompt_mode": "custom"}, base)
        self.assertEqual(first.status_code, 200)
        conflict = self.write(
            {"prompt": "Stale writer", "prompt_mode": "custom"}, base
        )
        self.assertEqual(conflict.status_code, 409)
        retry = self.write({"prompt": "First writer", "prompt_mode": "custom"}, base)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(first.json["revision"], retry.json["revision"])
        self.assertEqual(self.client.get(self.url).json["prompt"], "First writer")

    def test_bad_fields_recipes_provider_fail_and_reads_do_not_depend_on_seed_files(
        self,
    ):
        before = self.client.get(self.url).json
        for values in (
            {"prompt": None},
            {"prompt": "\ud800"},
            {"characters": [{"name": "x", "gender": "N", "desc": "\ud800"}]},
            {"characters": [{"name": "x", "gender": "bad", "desc": ""}]},
            {"glossary": [{"term": "x"}]},
            {"templates": []},
            {"templates": ["missing"]},
            {"engine": "missing"},
            {"prompt_mode": "custom", "prompt": ""},
            {"folder": "Other"},
            {"revision": "z" * 64},
        ):
            with self.subTest(values=values):
                self.assertEqual(self.write(values).status_code, 400)
                self.assertEqual(self.client.get(self.url).json, before)
        with patch(
            'scriptneko.bootstrap.context_migration.files',
            side_effect=PermissionError("SECRET"),
        ):
            response = self.client.patch(
                self.url, json={"revision": before["revision"], "prompt": "x"}
            )
            self.assertEqual(response.status_code, 200)
            self.assertNotIn("SECRET", response.get_data(as_text=True))
        self.assertEqual(self.client.get(self.url).json['prompt'], 'x')

    def test_unknown_bundle_version_cannot_be_read_or_overwritten(self):
        for bundle in ({"version": 2}, {}):
            with self.subTest(bundle=bundle):
                FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"_configuration": bundle})
                self.assertEqual(self.client.get(self.url).status_code, 503)
                result = self.client.patch(
                    self.url, json={"revision": "0" * 64, "prompt": "overwrite"}
                )
                self.assertEqual(result.status_code, 503)
                self.assertEqual(
                    self.runtime.project_catalog.get(fixture_project_id(self.runtime, "Fixture"))["_configuration"], bundle
                )

    def test_pair_switch_preserves_glossaries_and_imported_entries_block_language_change(
        self,
    ):
        first = self.write(
            {
                "prompt_mode": "default",
                "glossary": [{"term": "Hello", "trans": "Polish"}],
            }
        )
        self.assertEqual(first.status_code, 200)
        self.assertEqual(
            self.write(
                {
                    "target_locale": "de",
                    "glossary": [{"term": "Hello", "trans": "German"}],
                }
            ).status_code,
            200,
        )
        restored = self.write({"target_locale": "pl"})
        self.assertEqual(
            restored.json["glossary"], [{"term": "Hello", "trans": "Polish"}]
        )
        with fixture.data().connection() as connection:
            from fixture_data import insert_entry
            insert_entry(connection, 'Fixture', 'a.json', unit_id='one', source_text='Hello')
        before = self.client.get(self.url).json
        self.assertEqual(self.write({"target_locale": "de"}).status_code, 409)
        self.assertEqual(self.client.get(self.url).json, before)

    def test_provider_and_samples_consume_saved_bundle_from_one_snapshot(self):
        result = self.write(
            {
                "prompt_mode": "custom",
                "prompt": "Saved rules",
                "glossary": [{"term": "Hello", "trans": "Saved term"}],
                "characters": [
                    {"name": "Alice", "gender": "F", "desc": "Saved character"},
                    {"name": "", "gender": "M", "desc": "Default speaker"},
                ],
            }
        )
        self.assertEqual(result.status_code, 200)
        from scriptneko.domain.translation import build_request

        with patch.object(
            self.runtime.project_configuration,
            "context",
            wraps=self.runtime.project_configuration.context,
        ) as read:
            request = build_request(
                [("one", "N", "Hello Alice", "Alice")], {}, "Fixture/a.json", "offline",
                self.runtime.project_configuration.context(fixture_project_id(self.runtime, "Fixture")), project_id=self.project['id'],
            )
        self.assertEqual(read.call_count, 1)
        self.assertIn("Saved rules", request.system)
        self.assertIn("Saved term", request.system)
        self.assertIn("Saved character", request.system)
        self.assertIn("SPEAKER_FEMALE", request.user)
        sample = self.client.get(self.base + "/sample?id=one")
        self.assertEqual(sample.status_code, 200, sample.json)
        self.assertEqual(sample.json["filename"], "a.json")
        self.assertEqual(sample.json["gender"], "M")
        self.assertEqual(
            self.client.get(self.base + "/sample?id=absent").status_code, 404
        )
        self.assertEqual(self.client.get(self.base + "/sample?id=").status_code, 400)
        self.assertEqual(self.client.get(self.base + "/sample").status_code, 200)

    def test_current_acl_csrf_origin_and_removed_routes(self):
        self.assertEqual(self.app.test_client().get(self.url).status_code, 401)
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        self.assertEqual(member.get(self.url).status_code, 404)
        self.client.put(self.base + "/members/2")
        current = member.get(self.url).json
        self.assertEqual(member.get(self.base + "/sample").status_code, 200)
        self.assertEqual(
            member.patch(
                self.url, json={"revision": current["revision"], "prompt": "No"}
            ).status_code,
            403,
        )
        self.client.delete(self.base + "/members/2")
        self.assertEqual(member.get(self.url).status_code, 404)
        self.assertEqual(member.get(self.base + "/sample").status_code, 404)
        for headers in (
            {"X-CSRF-Token": "wrong"},
            {"Origin": "https://foreign.invalid"},
        ):
            self.assertEqual(
                self.client.patch(
                    self.url,
                    json={"revision": current["revision"], "prompt": "No"},
                    headers=headers,
                ).status_code,
                403,
            )
        for url, method in (
            ("/project/get_data/Fixture", "GET"),
            ("/project/get_sample_line/Fixture", "GET"),
            ("/project/save_data", "POST"),
        ):
            self.assertEqual(self.client.open(url, method=method).status_code, 404)

    def test_public_contract(self):
        schema = json.loads(
            (
                Path(__file__).resolve().parents[1]
                / "schemas/project-configuration.openapi.json"
            ).read_text(encoding="utf-8")
        )
        Draft202012Validator(
            {
                "$ref": "#/components/schemas/Configuration",
                "components": schema["components"],
            }
        ).validate(self.client.get(self.url).json)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"
