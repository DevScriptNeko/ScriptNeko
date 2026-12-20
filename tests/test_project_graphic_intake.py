"""Atomic ordinary dialogue/image intake on disposable local/team installations."""

from io import BytesIO
import json
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4

from PIL import Image
from werkzeug.datastructures import MultiDict

import test_plugin_app as fixture
from fixture_data import FixtureData
from test_project_imports import archive
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.services.edits import Actor, EditError
from scriptneko.domain.project_intake import valid_source_import_receipt, source_import_graphics_only


def picture(kind="PNG", *, color="red", animated=False):
    output = BytesIO()
    image = Image.new("RGB", (12, 8), color)
    if animated:
        image.save(output, kind, save_all=True, append_images=[Image.new("RGB", (12, 8), "blue")], duration=100)
    else:
        image.save(output, kind)
    return output.getvalue()


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = self.app.extensions["scriptneko"]
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.url = "/api/v1/projects/imports"
        self.png, self.jpeg = picture(), picture("JPEG")
        self.entries = [("scenes/story.json", b'{"entries":[{"id":"one","text":"Hello"}]}'),
                        ("graphics/ui/menu.png", self.png), ("graphics/cover.jpeg", self.jpeg)]

    def upload(self, entries=None, *, folder="Mixed", kinds=("dialogue", "image"), source="ja", target="de",
               zipped=False, token="e" * 32, client=None):
        entries = self.entries if entries is None else entries
        values = [("name", "Imported assets"), ("folder", folder), ("upload_id", token),
                  ("source_locale", source), ("target_locale", target)]
        if kinds is not ...:
            values.append(("import_kinds", json.dumps(kinds)))
        data = MultiDict(values)
        if zipped:
            data.add("file", (BytesIO(archive(entries)), "sources.zip"))
        else:
            data.add("paths", json.dumps([name for name, _ in entries]))
            for name, content in entries:
                data.add("files", (BytesIO(content), name.rsplit("/", 1)[-1]))
        return (client or self.client).post(self.url, data=data)

    def graphics(self, identity):
        result = self.client.get(f"/api/v1/projects/{identity}/graphics")
        self.assertEqual(result.status_code, 200, result.json)
        return result.json["graphics"]

    def assert_absent(self, folder):
        self.assertFalse((self.runtime.paths.projects / folder).exists())
        with self.runtime.project_work() as work:
            self.assertIsNone(work.projects.at_location(folder))
        self.assertEqual(list(self.runtime.paths.root.glob("project-import-*")), [])

    def test_three_scopes_route_real_png_jpeg_and_text_for_collections_and_zip(self):
        for zipped in (False, True):
            for kinds in (["dialogue"], ["image"], ["dialogue", "image"]):
                folder = f"Scope-{zipped}-{'-'.join(kinds)}"
                with self.subTest(zip=zipped, kinds=kinds):
                    result = self.upload(folder=folder, kinds=kinds, zipped=zipped)
                    self.assertEqual(result.status_code, 201, result.json)
                    pid = result.json["project"]["id"]
                    expected_text = ["scenes/story.json"] if "dialogue" in kinds else []
                    self.assertEqual(result.json["files"], expected_text)
                    self.assertEqual(result.json["dialogue_count"], len(expected_text))
                    self.assertEqual(result.json["import_kinds"], kinds)
                    self.assertEqual(result.json["graphics_count"], 2 if "image" in kinds else 0)
                    saved = self.client.get(f"/api/v1/projects/{pid}").json
                    self.assertEqual(saved["import_kinds"], kinds)
                    self.assertEqual(saved["graphics_count"], result.json["graphics_count"])
                    assets = self.graphics(pid)
                    self.assertEqual(len(assets), result.json["graphics_count"])
                    self.assertEqual({asset["game_path"] for asset in assets},
                                     {name for name, _ in self.entries[1:]} if "image" in kinds else set())
                    for asset in assets:
                        source = asset["source"]
                        self.assertEqual(source["locale"], "ja")
                        base = f'/api/v1/projects/{pid}/graphics/{asset["id"]}/versions/{source["id"]}'
                        raw = self.client.get(base + "/download")
                        self.assertEqual(raw.status_code, 200)
                        self.assertEqual(raw.data, dict(self.entries)[asset["game_path"]])
                        thumb = self.client.get(base + "/thumbnail")
                        self.assertEqual(thumb.status_code, 200)
                        with Image.open(BytesIO(thumb.data)) as preview:
                            self.assertLessEqual(max(preview.size), 512)
                    for name, content in self.entries:
                        selected = ("dialogue" if name.endswith(".json") else "image") in kinds
                        path = self.runtime.paths.projects / folder / name
                        self.assertEqual(path.exists(), selected)
                        if selected:
                            self.assertEqual(path.read_bytes(), content)

    def test_default_both_and_deduplicated_blobs_replay_without_decoding_or_duplicate_assets(self):
        entries = [("first/menu.png", self.png), ("second/menu.png", self.png)]
        result = self.upload(entries, kinds=...)
        self.assertEqual(result.status_code, 201, result.json)
        pid = result.json["project"]["id"]
        self.assertEqual(result.json["import_kinds"], ["dialogue", "image"])
        before = {asset["id"] for asset in self.graphics(pid)}
        with patch.object(self.runtime.project_graphics.images, "prepare", side_effect=AssertionError("Replay must not decode")):
            replay = self.upload(list(reversed(entries)), kinds=["dialogue", "image"])
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual({asset["id"] for asset in self.graphics(pid)}, before)
        with self.runtime.project_work() as work:
            count = work.connection.execute("SELECT count(*) FROM project_graphic_blobs WHERE project_id=?", (pid,)).fetchone()[0]
        self.assertEqual(count, 1)

    def test_invalid_selected_images_reject_the_complete_import(self):
        damaged = bytearray(self.png)
        damaged[-8] ^= 1
        cases = [("fake.png", b'<svg onload="active"/>'), ("wrong.jpg", self.png),
                 ("crc.png", bytes(damaged)), ("truncated.png", self.png[:30]),
                 ("animated.png", picture(animated=True))]
        for name, content in cases:
            for zipped in (False, True):
                with self.subTest(name=name, zip=zipped):
                    result = self.upload([self.entries[0], ("images/" + name, content)], folder="Invalid", zipped=zipped)
                    self.assertEqual(result.status_code, 400, result.json)
                    self.assert_absent("Invalid")
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute("SELECT count(*) FROM project_graphics").fetchone()[0], 0)

    def test_deselected_images_are_not_decoded_or_published(self):
        with patch.object(self.runtime.project_graphics.images, "prepare", side_effect=AssertionError("Deselected image decoded")):
            for zipped in (False, True):
                folder = "TextOnly-" + str(zipped)
                result = self.upload([self.entries[0], ("images/broken.png", b'not an image')],
                                     folder=folder, kinds=["dialogue"], zipped=zipped)
                self.assertEqual(result.status_code, 201, result.json)
                self.assertEqual(result.json["graphics_count"], 0)
                self.assertFalse((self.runtime.paths.projects / folder / "images/broken.png").exists())

    def test_scope_and_languages_are_frozen_and_malformed_scope_is_rejected(self):
        first = self.upload()
        self.assertEqual(first.status_code, 201, first.json)
        for options in ({"kinds": ["dialogue"]}, {"kinds": ["image"]}, {"source": "en"}, {"target": "pl"}):
            self.assertEqual(self.upload(**options).status_code, 409)
        self.assertEqual(len(self.graphics(first.json["project"]["id"])), 2)
        for kinds in ([], None, ["unknown"], ["image", "image"], ["image", "dialogue"], "image", [False]):
            with self.subTest(kinds=kinds):
                self.assertEqual(self.upload(folder="BadSelection", kinds=kinds).status_code, 400)
                self.assert_absent("BadSelection")

    def test_image_only_finalizes_without_a_recipe_but_requires_an_actual_image(self):
        result = self.upload(kinds=["image"])
        self.assertEqual(result.status_code, 201, result.json)
        pid = result.json["project"]["id"]
        self.assertEqual(result.json["files"], [])
        self.patch_glossary_without_recipes(pid)
        finalized = self.client.post(f"/api/v1/projects/{pid}/finalize", json={"templates": []})
        self.assertEqual(finalized.status_code, 200, finalized.json)
        self.assertEqual(finalized.json["templates"], [])
        self.assertEqual(finalized.json["status"], "active")
        empty = self.upload([self.entries[0]], folder="NoImages", kinds=["image"])
        self.assertEqual(empty.status_code, 400, empty.json)
        self.assert_absent("NoImages")

    def test_default_both_with_only_images_finalizes_but_mixed_sources_still_require_recipes(self):
        image_only = self.upload(self.entries[1:], folder="AvailableImages", kinds=...)
        self.assertEqual(image_only.status_code, 201, image_only.json)
        self.assertEqual(image_only.json["import_kinds"], ["dialogue", "image"])
        self.assertEqual(image_only.json["dialogue_count"], 0)
        self.assertEqual(image_only.json["graphics_count"], 2)
        identity = image_only.json["project"]["id"]
        self.patch_glossary_without_recipes(identity)
        self.assertEqual(self.client.post(f"/api/v1/projects/{identity}/finalize", json={"templates": []}).status_code, 200)
        mixed = self.upload(folder="MixedNeedsRecipe")
        identity = mixed.json["project"]["id"]
        base = f"/api/v1/projects/{identity}/configuration"
        configuration = self.client.get(base).json
        self.assertEqual(self.client.patch(base, json={"revision": configuration["revision"], "templates": []}).status_code, 400)
        result = self.client.post(f"/api/v1/projects/{identity}/finalize", json={"templates": []})
        self.assertEqual(result.status_code, 400, result.json)
        self.assertEqual(self.client.get(f"/api/v1/projects/{identity}").json["status"], "draft")

    def patch_glossary_without_recipes(self, identity):
        base = f"/api/v1/projects/{identity}/configuration"
        configuration = self.client.get(base).json
        changed = self.client.patch(base, json={"revision": configuration["revision"], "templates": [],
                                              "glossary": [{"term": "Menu", "trans": "Localized menu"}]})
        self.assertEqual(changed.status_code, 200, changed.json)
        self.assertEqual(changed.json["glossary"], [{"term": "Menu", "trans": "Localized menu"}])

    def test_graphic_game_path_preserves_leading_spaces_and_nfc(self):
        name = " graphics/cafe\u0301.png"
        imported = self.upload([(name, self.png)], kinds=["image"])
        self.assertEqual(imported.status_code, 201, imported.json)
        asset = self.graphics(imported.json["project"]["id"])[0]
        self.assertEqual(asset["game_path"], " graphics/caf\u00e9.png")
        self.assertTrue((self.runtime.paths.projects / "Mixed/ graphics/caf\u00e9.png").is_file())

    def test_creation_defaults_do_not_enable_an_existing_or_explicitly_disabled_project(self):
        old = fixture.project_id()
        self.assertFalse(self.runtime.project_features.read(Actor(1), old)["allow_graphics"])
        for explicit in (None, False):
            values = {"folder": "Fresh-" + uuid4().hex, "name": "Fresh"}
            if explicit is not None:
                values["allow_graphics"] = explicit
            project = self.runtime.projects.create(1, values)
            self.assertEqual(self.runtime.project_features.read(Actor(1), project["id"])["allow_graphics"], explicit is None)
        self.assertFalse(self.runtime.project_features.read(Actor(1), old)["allow_graphics"])

    def test_graphic_failure_rolls_back_database_and_commit_failure_is_recoverable(self):
        original = self.runtime.project_graphics.import_asset_prepared_in_work
        calls = []

        def failed_second(*args):
            calls.append(1)
            if len(calls) == 2:
                raise EditError("invalid", "Synthetic second-image failure")
            return original(*args)

        with patch.object(self.runtime.project_graphics, "import_asset_prepared_in_work", failed_second):
            self.assertEqual(self.upload(folder="FailedImage").status_code, 400)
        self.assert_absent("FailedImage")
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute("SELECT count(*) FROM project_graphics").fetchone()[0], 0)
        with patch.object(ProjectsUnitOfWork, "commit", side_effect=sqlite3.OperationalError("PRIVATE")):
            result = self.upload(folder="RecoverImages")
        self.assertEqual(result.status_code, 503, result.json)
        self.assertTrue((self.runtime.paths.projects / "RecoverImages/graphics/ui/menu.png").exists())
        retried = self.upload(folder="RecoverImages")
        self.assertEqual(retried.status_code, 201, retried.json)
        self.assertEqual(len(self.graphics(retried.json["project"]["id"])), 2)
        self.assertEqual(self.upload(folder="RecoverImages").status_code, 200)

    def test_historical_receipt_requires_explicit_dialogue_replay_and_never_imports_images(self):
        entries = [self.entries[0], ("images/historical.png", b'opaque historical image')]
        first = self.upload(entries, kinds=["dialogue"], zipped=True)
        self.assertEqual(first.status_code, 201, first.json)
        pid = first.json["project"]["id"]
        metadata = self.runtime.project_catalog.get(pid)
        receipt = {key: metadata["_archive_import"][key] for key in ("upload_id", "name", "sha256", "actor_id")}
        FixtureData(self.runtime.paths.database).patch_project_metadata("Mixed", {"_archive_import": receipt, "allow_graphics": False})
        self.assertEqual(self.client.get(f"/api/v1/projects/{pid}").json["import_kinds"], ["dialogue"])
        self.assertEqual(self.upload(entries, zipped=True).status_code, 409)
        migrated = self.upload(entries, kinds=["dialogue"], zipped=True)
        self.assertEqual(migrated.status_code, 200, migrated.json)
        self.assertEqual(self.runtime.project_catalog.get(pid)["_archive_import"]["version"], 2)
        self.assertFalse(self.runtime.project_features.read(Actor(1), pid)["allow_graphics"])
        with self.runtime.project_work() as work:
            self.assertEqual(work.connection.execute("SELECT count(*) FROM project_graphics WHERE project_id=?", (pid,)).fetchone()[0], 0)


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"


class ReceiptContractTests(unittest.TestCase):
    def test_backup_and_import_share_closed_evidence_and_graphics_only_policy(self):
        legacy = {"upload_id": "a" * 32, "sha256": "b" * 64, "name": "Fixture", "actor_id": 1}
        current = legacy | {"version": 2, "import_kinds": ["dialogue", "image"],
                            "graphics_count": 2, "dialogue_count": 0,
                            "source_locale": "ja", "target_locale": "pl"}
        self.assertTrue(valid_source_import_receipt(legacy))
        self.assertTrue(valid_source_import_receipt(current))
        self.assertTrue(source_import_graphics_only({"_archive_import": current}))
        self.assertFalse(source_import_graphics_only({"_archive_import": legacy}))
        for changes in ({"version": 2.0}, {"version": True}, {"graphics_count": True},
                        {"dialogue_count": -1}, {"graphics_count": 5001}, {"actor_id": True},
                        {"source_locale": "JA"}, {"import_kinds": ["image", "dialogue"]},
                        {"import_kinds": ["dialogue"]}, {"unexpected": "field"}):
            with self.subTest(changes=changes):
                receipt = current | changes
                self.assertFalse(valid_source_import_receipt(receipt))
                self.assertFalse(source_import_graphics_only({"_archive_import": receipt}))
