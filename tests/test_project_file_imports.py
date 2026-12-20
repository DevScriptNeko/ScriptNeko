"""Canonical loose/folder imports through real local/team HTTP boundaries."""

from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator
from werkzeug.datastructures import MultiDict
from werkzeug.exceptions import RequestEntityTooLarge

import test_plugin_app as fixture
from test_project_imports import archive
from test_spreadsheet_recipes import workbook
from scriptneko.adapters.persistence.projects import ProjectsUnitOfWork
from scriptneko.adapters.project_archives import ProjectArchives
from scriptneko.adapters.http.projects import ImportFormParser
from scriptneko.services.projects import ProjectError


class Scenarios:
    def setUp(self):
        self.app = fixture.application.app
        self.app.config["SCRIPTNEKO_PROFILE"] = self.profile
        self.runtime = self.app.extensions["scriptneko"]
        self.client = self.app.test_client()
        fixture.authenticate(self.client)
        self.url = "/api/v1/projects/imports"

    def upload(self, entries=None, *, folder="Files", client=None, token="f" * 32,
               paths=None, extra=()):
        entries = entries if entries is not None else [("scenes/a.json", b'{"text":"Hello"}')]
        data = MultiDict([
            ("name", "Loose sources"), ("folder", folder), ("upload_id", token),
            ("paths", json.dumps([path for path, _ in entries] if paths is None else paths)),
        ])
        for name, raw in entries:
            data.add("files", (BytesIO(raw), name.rsplit("/", 1)[-1]))
        for key, value in extra:
            data.add(key, value)
        return (client or self.client).post(self.url, data=data)

    def assert_absent(self, folder):
        self.assertFalse((self.runtime.paths.projects / folder).exists())
        with self.runtime.project_work() as work:
            self.assertIsNone(work.projects.at_location(folder))
        self.assertEqual(list(self.runtime.paths.root.glob("project-import-*")), [])

    def test_exfat_rejects_loose_files_before_staging(self):
        with patch('scriptneko.adapters.project_archives.filesystem_name', return_value='exFAT'), \
             patch.object(self.runtime.project_archives, 'stage_files', side_effect=AssertionError('staging was reached')):
            result = self.upload(folder='ExfatLoose')
        self.assertEqual(result.status_code, 409, result.json)
        self.assertEqual(result.json['code'], 'unsupported_filesystem')
        self.assert_absent('ExfatLoose')

    def test_real_spreadsheets_and_text_formats_preserve_nested_paths_and_bytes(self):
        entries = [
            ("scenes/日本語.txt", "Dialogue\r\nZażółć\n".encode()),
            ("scenes/story.json", b'{"entries":[{"text":"Hello"}]}'),
            *[("tables/scene." + kind, workbook(kind)) for kind in ("csv", "xls", "xlsx", "ods")],
            ("localization/ui.xml", b'<strings><text>Hello</text></strings>'),
            ("localization/ui.xliff", b'<xliff version="1.2"/>'),
            ("script/chapter.sc", b'\x00opaque\xffscript source'),
        ]
        result = self.upload(entries)
        self.assertEqual(result.status_code, 201, result.json)
        self.assertEqual(result.json["files"], sorted(path for path, _ in entries))
        self.assertEqual(result.json["project"]["status"], "draft")
        for name, raw in entries:
            self.assertEqual((self.runtime.paths.projects / "Files" / name).read_bytes(), raw)

    def test_retry_is_order_independent_and_never_replaces_later_changes(self):
        entries = [("scenes/a.json", b'{}'), ("text/b.txt", b'B')]
        first = self.upload(entries)
        self.assertEqual(first.status_code, 201, first.json)
        edited = self.runtime.paths.projects / "Files/scenes/a.json"
        edited.write_bytes(b'Later changes')
        replay = self.upload(list(reversed(entries)))
        self.assertEqual(replay.status_code, 200, replay.json)
        self.assertEqual(replay.json["project"]["id"], first.json["project"]["id"])
        self.assertEqual(edited.read_bytes(), b'Later changes')
        self.assertEqual(self.upload(entries, token="a" * 32).status_code, 409)
        self.assertEqual(self.upload([(entries[0][0], b'changed'), entries[1]]).status_code, 409)
        self.assertEqual(self.upload([("renamed.json", b'{}'), entries[1]]).status_code, 409)
        self.assertEqual(edited.read_bytes(), b'Later changes')

    def test_nfc_paths_have_one_stable_spelling_and_receipt(self):
        first = self.upload([("scenes/cafe\u0301.txt", b'Hi')])
        self.assertEqual(first.status_code, 201, first.json)
        self.assertEqual(first.json["files"], ["scenes/caf\u00e9.txt"])
        self.assertEqual(self.upload([("scenes/caf\u00e9.txt", b'Hi')]).status_code, 200)

    def test_unsafe_paths_aliases_and_unlisted_extensions_never_publish(self):
        collections = [
            [("../escape.txt", b'X')], [("/absolute.txt", b'X')],
            [("C:/absolute.txt", b'X')], [("a\\escape.txt", b'X')],
            [("CON.txt", b'X')], [("trailing./a.txt", b'X')],
            [("a?.txt", b'X')], [("a\x00.txt", b'X')],
            [("x" * 256 + ".txt", b'X')], [("\U0001f600" * 129 + ".txt", b'X')],
            [("/".join(["folder"] * 33) + "/a.txt", b'X')],
            [("a.json", b'X'), ("A.json", b'Y')],
            [("caf\u00e9.txt", b'X'), ("cafe\u0301.txt", b'Y')],
            [("Scene/a.txt", b'X'), ("scene/b.txt", b'Y')],
            [("a.json", b'X'), ("a.json/child.txt", b'Y')],
            [("unsafe.exe", b'MZ')], [("unsafe.dll", b'MZ')],
            [("unsafe.svg", b'<svg/>')], [("macro.xlsm", b'unsafe')],
            [("wrong.xlx", b'unsupported typo')],
        ]
        for entries in collections:
            with self.subTest(paths=[name for name, _ in entries]):
                result = self.upload(entries, folder="Rejected")
                self.assertEqual(result.status_code, 400, result.json)
                self.assert_absent("Rejected")

    def test_multipart_requires_one_mode_and_one_exact_path_per_file(self):
        cases = [
            {"paths": []}, {"paths": {}}, {"paths": [False]},
            {"paths": ["one.txt", "two.txt"]},
            {"extra": [("name", "Second name")]},
            {"extra": [("unknown", "value")]},
            {"extra": [("file", (BytesIO(archive()), "also.zip"))]},
        ]
        for options in cases:
            with self.subTest(options=list(options)):
                result = self.upload(folder="BadShape", **options)
                self.assertEqual(result.status_code, 400, result.json)
                self.assert_absent("BadShape")
        bad_json = MultiDict([
            ("name", "Bad"), ("folder", "BadShape"), ("upload_id", "f" * 32),
            ("paths", "[not-json"), ("files", (BytesIO(b'Hi'), "one.txt")),
        ])
        self.assertEqual(self.client.post(self.url, data=bad_json).status_code, 400)
        self.assert_absent("BadShape")

    def test_auth_precedes_multipart_decoding_and_revocation_precedes_publish(self):
        member = self.app.test_client()
        fixture.authenticate(member, admin=False)
        with patch("flask.wrappers.Request._load_form_data", side_effect=AssertionError("Body must not be parsed")):
            self.assertEqual(self.upload(client=self.app.test_client()).status_code, 401)
            self.assertEqual(self.upload(client=member).status_code, 403)
        stage = self.runtime.project_archives.stage_files

        @contextmanager
        def revoke(files, **options):
            with stage(files, **options) as staged:
                fixture.data().active(1, False)
                yield staged

        with patch.object(self.runtime.project_archives, "stage_files", revoke):
            self.assertEqual(self.upload(folder="Revoked").status_code, 401)
        self.assert_absent("Revoked")

    def test_failed_commit_recovers_the_same_collection_without_overwrite(self):
        with patch.object(ProjectsUnitOfWork, "commit", side_effect=sqlite3.OperationalError("PRIVATE DB")):
            result = self.upload(folder="Recovery")
        self.assertEqual(result.status_code, 503, result.json)
        self.assertNotIn("PRIVATE", result.get_data(as_text=True))
        original = (self.runtime.paths.projects / "Recovery/scenes/a.json").read_bytes()
        retry = self.upload(folder="Recovery")
        self.assertEqual(retry.status_code, 201, retry.json)
        self.assertEqual((self.runtime.paths.projects / "Recovery/scenes/a.json").read_bytes(), original)
        self.assertEqual(self.upload(folder="Recovery").status_code, 200)

    def test_file_count_and_per_file_and_total_limits_are_enforced(self):
        for property_name, limit, entries in (
            ("max_files", 1, [("a.txt", b'A'), ("b.txt", b'B')]),
            ("max_file_bytes", 2, [("a.txt", b'ABC')]),
            ("max_bytes", 3, [("a.txt", b'AB'), ("b.txt", b'CD')]),
        ):
            with self.subTest(limit=property_name), patch.object(self.runtime.project_archives, property_name, limit):
                result = self.upload(entries, folder="Limit")
                self.assertEqual(result.status_code, 413, result.json)
                self.assert_absent("Limit")
        with patch.object(self.runtime.project_archives, "max_file_bytes", 2):
            self.assertEqual(self.upload([("a.txt", b'AB')]).status_code, 201)

    def test_valid_collection_can_exceed_werkzeug_default_part_count(self):
        entries = [(f"rows/{index:04}.txt", b'X') for index in range(1001)]
        result = self.upload(entries)
        self.assertEqual(result.status_code, 201, result.json)
        self.assertEqual(len(result.json["files"]), 1001)

    def test_documented_multipart_schema_accepts_only_one_mode(self):
        document = json.loads((Path(__file__).resolve().parents[1] / "schemas/projects.openapi.json").read_text(encoding="utf-8"))
        schema = document["paths"][self.url]["post"]["requestBody"]["content"]["multipart/form-data"]["schema"]
        validator = Draft202012Validator(schema)
        base = {"name": "Test", "folder": "Test", "upload_id": "a" * 32}
        validator.validate(base | {"file": "binary"})
        validator.validate(base | {"files": ["binary"], "paths": '["one.txt"]'})
        self.assertFalse(validator.is_valid(base))
        self.assertFalse(validator.is_valid(base | {"file": "zip", "files": ["binary"], "paths": '["one.txt"]'}))


class LocalTests(Scenarios, fixture.AppTestCase):
    profile = "local"


class TeamTests(Scenarios, fixture.AppTestCase):
    profile = "team"


class StorageTests(unittest.TestCase):
    def test_parser_closes_partial_files_on_too_many_parts_or_truncated_body(self):
        body = (
            b'--test\r\nContent-Disposition: form-data; name="files"; filename="a.txt"\r\n\r\nOne\r\n'
            b'--test\r\nContent-Disposition: form-data; name="files"; filename="b.txt"\r\n\r\nTwo\r\n'
            b'--test--\r\n'
        )
        for raw, limit in ((body, 1), (body[:-14], 10)):
            opened = []

            def factory(**kwargs):
                stream = BytesIO()
                opened.append(stream)
                return stream

            parser = ImportFormParser(stream_factory=factory, max_form_parts=limit)
            if limit == 1:
                with self.assertRaises(RequestEntityTooLarge):
                    parser.parse(BytesIO(raw), "multipart/form-data", len(raw), {"boundary": "test"})
            else:
                _, _, files = parser.parse(BytesIO(raw), "multipart/form-data", len(raw), {"boundary": "test"})
                self.assertEqual(len(files), 0)
            self.assertTrue(opened)
            self.assertTrue(all(stream.closed for stream in opened))

    def test_failed_stream_does_not_publish_or_keep_partial_staging(self):
        class Broken:
            def read(self, size):
                raise OSError("PRIVATE storage failure")

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "projects"
            storage = ProjectArchives(root)
            with self.assertRaises(ProjectError) as error, storage.stage_files([
                ("a.txt", BytesIO(b'Complete first file')), ("b.txt", Broken()),
            ]):
                self.fail("Broken stream cannot reach publication")
            self.assertEqual(error.exception.code, "unavailable")
            self.assertNotIn("PRIVATE", str(error.exception))
            self.assertEqual(list(Path(temporary).iterdir()), [root])
            self.assertEqual(list(root.iterdir()), [])
