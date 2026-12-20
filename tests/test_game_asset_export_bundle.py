"""Native delivery ZIPs: authorized immutable outputs and bounded spool lifetime."""

from dataclasses import replace
from io import BytesIO
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZIP_STORED, ZipFile

import test_plugin_app as fixture
import test_game_asset_imports as native_import
import test_game_asset_exports as native_export
from scriptneko.adapters import game_asset_exports as delivery
from scriptneko.sdk import (
    CodecRef,
    GameAssetRule,
    GameAssetError,
    GameSource,
    SingleFileArchiveCodec,
)


class NativeExportBundleTests(fixture.AppTestCase):
    setUp = native_import.NativeImportTests.setUp
    post = native_import.NativeImportTests.post
    ready = native_import.NativeImportTests.ready
    wait_export = native_export.NativeExportTests.wait_export

    def prepared(self, *, large=False):
        names = ("game/日本語/scene.int", "data/画像/image.int")
        self.inputs = dict(zip(names, self.inputs.values(), strict=True))
        sources = tuple(
            replace(source, name=name)
            for source, name in zip(self.profile.sources, names, strict=True)
        )
        if large:
            raw = bytes(range(256)) * (9 * 1024 * 4)
            codec = SingleFileArchiveCodec("fixture:bundle")
            self.runtime.game_assets.register_archive_codec(codec)
            name = "data/opaque/native.bin"
            self.inputs[name] = raw
            sources += (
                GameSource(
                    name,
                    CodecRef(
                        codec.codec_id, codec.version, {"member_name": "native.bin"}
                    ),
                    (GameAssetRule("*", "passthrough"),),
                ),
            )
        self.profile = replace(
            self.profile, profile_id="fixture:bundle-game", sources=sources
        )
        self.runtime.game_assets.register_game_profile(self.profile)
        self.values["profile_id"] = self.profile.profile_id
        response = self.post()
        self.assertEqual(response.status_code, 202, response.json)
        result = self.ready()
        self.project_id = result["project"]["id"]
        self.operation = uuid4().hex
        self.exports = self.runtime.game_asset_exports
        self.exports.prepare(1, self.project_id, self.operation, include_images=True)
        self.wait_export(self.operation)
        self.directory = self.service._directory(self.operation)
        self.url = f"/api/v1/projects/{self.project_id}/game-assets/exports/{self.operation}/bundle"
        self.before = {
            path.relative_to(self.directory).as_posix()
            for path in self.directory.rglob("*")
        }

    def tracked(self):
        streams, original = [], delivery._BundleFile

        def create(*args, **kwargs):
            stream = original(*args, **kwargs)
            streams.append(stream)
            return stream

        return streams, patch.object(delivery, "_BundleFile", side_effect=create)

    def assert_clean(self, streams):
        self.assertTrue(streams)
        self.assertTrue(all(stream.closed for stream in streams))
        self.assertNotIn(self.operation, self.exports._bundles)
        self.assertEqual(
            {
                path.relative_to(self.directory).as_posix()
                for path in self.directory.rglob("*")
            },
            self.before,
        )

    def test_http_exact_unicode_paths_zip64_rollover_and_close_release_admission(self):
        self.prepared(large=True)
        streams, allocation = self.tracked()
        with allocation:
            response = self.client.get(self.url, buffered=False)
            self.addCleanup(response.close)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "application/zip")
            self.assertTrue(response.cache_control.no_store)
            self.assertTrue(response.cache_control.private)
            self.assertFalse(response.cache_control.public)
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertIn(
                f"scriptneko-native-{self.operation}.zip",
                response.headers["Content-Disposition"],
            )
            self.assertTrue(streams[0]._rolled)
            self.assertFalse(streams[0].closed)
            self.assertEqual(self.client.get(self.url).status_code, 409)
            self.assertEqual(len(streams), 1)
            data = response.get_data()
            self.assertEqual(int(response.headers["Content-Length"]), len(data))
            with ZipFile(BytesIO(data)) as archive:
                self.assertEqual(set(archive.namelist()), set(self.inputs))
                self.assertEqual(
                    {item.filename: archive.read(item) for item in archive.infolist()},
                    self.inputs,
                )
                self.assertTrue(
                    all(
                        item.compress_type == ZIP_STORED and item.extract_version >= 45
                        for item in archive.infolist()
                    )
                )
                self.assertIsNone(archive.testzip())
            response.close()
            self.assert_clean(streams)
            retry = self.client.get(self.url, buffered=False)
            self.addCleanup(retry.close)
            self.assertEqual(retry.status_code, 200)
            retry.close()
        self.assert_clean(streams)

    def test_scope_owner_project_ready_and_query_rejections_precede_allocation(self):
        self.prepared()
        with patch.object(delivery, "_BundleFile") as allocation:
            self.assertEqual(
                self.runtime.app.test_client().get(self.url).status_code, 401
            )
            member = self.runtime.app.test_client()
            fixture.authenticate(member, admin=False)
            self.assertEqual(member.get(self.url).status_code, 403)
            self.assertEqual(
                self.client.get(
                    self.url.replace(self.project_id, fixture.project_id())
                ).status_code,
                404,
            )
            job = self.service._load(self.operation)
            job["actor_id"] = 2
            self.service._save(job)
            self.assertEqual(self.client.get(self.url).status_code, 404)
            job["actor_id"], job["state"] = 1, "preparing"
            self.service._save(job)
            self.assertEqual(self.client.get(self.url).status_code, 404)
            job["state"] = "ready"
            self.service._save(job)
            self.assertEqual(self.client.get(self.url + "?anything=1").status_code, 400)
            allocation.assert_not_called()

    def test_same_size_tampering_fails_hash_check_and_closes_all_staging(self):
        self.prepared()
        name = next(iter(self.inputs))
        path = self.directory / "delivery" / name
        data = path.read_bytes()
        path.write_bytes(bytes([data[0] ^ 1]) + data[1:])
        streams, allocation = self.tracked()
        with allocation:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 409, response.json)
        self.assertEqual(response.json["code"], "output_changed")
        self.assert_clean(streams)
        self.assertEqual(self.service._load(self.operation)["state"], "ready")

    def test_final_authorization_rejects_an_actor_revoked_after_copy(self):
        self.prepared()
        original, calls = self.exports._ready_job, []

        def ready(*args):
            calls.append(True)
            if len(calls) == 2:
                with self.runtime.project_work(write=True) as work:
                    work.connection.execute(
                        "UPDATE translator_users SET is_active=0 WHERE id=1"
                    )
                    work.commit()
            return original(*args)

        streams, allocation = self.tracked()
        with allocation, patch.object(self.exports, "_ready_job", side_effect=ready):
            response = self.client.get(self.url)
        self.assertEqual(len(calls), 2)
        self.assertEqual(response.status_code, 401, response.json)
        self.assert_clean(streams)

    def test_portable_metadata_limits_and_disk_admission_precede_temp_allocation(self):
        self.prepared()
        job = self.service._load(self.operation)
        outputs = job["outputs"]
        first = outputs[0]
        cases = [
            [first] * (delivery.MAX_GAME_SOURCES + 1),
            [first | {"size": delivery.MAX_ARCHIVE_BYTES + 1}],
            [
                first | {"name": "first", "size": delivery.MAX_ARCHIVE_BYTES // 2 + 1},
                first | {"name": "second", "size": delivery.MAX_ARCHIVE_BYTES // 2 + 1},
            ],
            [first | {"name": "../escape"}],
            [first | {"size": True}],
            [first | {"sha256": "invalid"}],
            [first | {"name": "A"}, first | {"name": "a"}],
            [first | {"name": "dir"}, first | {"name": "dir/file"}],
            [first | {"name": "é.dat"}, first | {"name": "e\u0301.dat"}],
        ]
        with patch.object(delivery, "_BundleFile") as allocation:
            for values in cases:
                with self.subTest(outputs=values[:2]):
                    job["outputs"] = values
                    self.service._save(job)
                    response = self.client.get(self.url)
                    self.assertIn(response.status_code, (409, 413), response.json)
            job["outputs"] = outputs
            self.service._save(job)
            _outputs, maximum = self.exports._bundle_outputs(job)
            with patch.object(
                delivery.shutil,
                "disk_usage",
                return_value=SimpleNamespace(free=maximum + delivery._RESERVE - 1),
            ):
                response = self.client.get(self.url)
            self.assertEqual(response.status_code, 507, response.json)
            allocation.assert_not_called()
        self.assertNotIn(self.operation, self.exports._bundles)

    def test_copy_disk_pressure_and_response_failure_always_close_and_release(self):
        self.prepared()
        streams, allocation = self.tracked()
        calls = []

        def space(_directory):
            calls.append(True)
            return SimpleNamespace(
                free=delivery.MAX_ARCHIVE_BYTES
                if len(calls) == 1
                else delivery._RESERVE - 1
            )

        with allocation:
            with patch.object(delivery.shutil, "disk_usage", side_effect=space):
                response = self.client.get(self.url)
            self.assertEqual(response.status_code, 507, response.json)
            self.assert_clean(streams)
            with patch(
                "scriptneko.adapters.http.game_assets.send_file",
                side_effect=OSError("simulated response failure"),
            ):
                response = self.client.get(self.url)
            self.assertEqual(response.status_code, 503, response.json)
        self.assert_clean(streams)


class NativeBundleBoundsTests(unittest.TestCase):
    def test_exact_native_size_ceiling_has_separately_bounded_zip_headers(self):
        output = {
            "name": "game/日本語/archive.bin",
            "size": delivery.MAX_ARCHIVE_BYTES,
            "sha256": "a" * 64,
        }
        outputs, maximum = delivery.GameAssetExports._bundle_outputs(
            {"outputs": [output]}
        )
        self.assertEqual(outputs, (output,))
        self.assertEqual(
            maximum,
            delivery.MAX_ARCHIVE_BYTES
            + 1024
            + 256
            + 2 * len(output["name"].encode("utf-8")),
        )
        with self.assertRaises(GameAssetError):
            delivery.GameAssetExports._bundle_outputs(
                {"outputs": [output | {"size": output["size"] + 1}]}
            )


if __name__ == "__main__":
    unittest.main()
