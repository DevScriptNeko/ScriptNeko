# SPDX-License-Identifier: GPL-3.0-only
"""Capture JSON → committed edits → player table, including reimport and policy races."""

from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from fixture_data import FixtureData
import test_plugin_app as fixture
from scriptneko.adapters import ocr_export
from scriptneko.resources import application_root
from scriptneko.services import ocr_patch
from scriptneko.services.edits import Actor, EditError

RECIPE = {
    "name": "ScriptNeko OCR v1", "schema_version": 2, "file_extension": ".ocr.json",
    "template_type": "json", "config": {"mapping": {
        "records": ["entries", {"each": True}],
        "id": {"mode": "field", "value": {"pointer": "/id"}},
        "sources": [{"pointer": "/text"}], "targets": ["/text"], "target_mode": "overwrite",
    }},
}
DIRECT = RECIPE | {
    "name": "ScriptNeko OCR v2",
    "config": {"mapping": RECIPE["config"]["mapping"] | {
        "targets": ["/translation"], "target_mode": "separate",
    }},
}
PLAYER = {
    "ScriptNekoOCR.exe", "LICENSE", "ScriptNekoOCR-source.zip",
    "tessdata/LICENSE", "tessdata/NOTICE", "tessdata/jpn.traineddata", "tessdata/jpn_vert.traineddata",
}


def key(normalized):
    return sha256(normalized.encode("utf-8")).hexdigest()


def row(source, target):
    return key(source), source, target


class OcrTableTests(TestCase):
    def test_screen_keys_add_only_cjk_aliases_within_wire_limits(self):
        lines = [row("星 の 光", "Starlight"), row("a part", "separate"), row("星 の 光", None)]
        raw = ocr_patch.translation_table(lines)
        expected = raw + key("星の光").encode() + b"\t" + b64encode(b"Starlight") + b"\n"
        self.assertEqual(ocr_patch.translation_table(lines, screen_keys=True), expected)
        with patch.object(ocr_patch, "MAX_ENTRIES", 2), self.assertRaises(EditError) as error:
            ocr_patch.translation_table(lines[:2], screen_keys=True)
        self.assertEqual(error.exception.code, "too_large")
        with patch.object(ocr_patch, "MAX_TABLE_BYTES", len(expected)-1), self.assertRaises(EditError) as error:
            ocr_patch.translation_table(lines, screen_keys=True)
        self.assertEqual(error.exception.code, "too_large")

    def test_screen_collisions_do_not_leak_a_different_translation(self):
        for variant in ("星の光", "星の 光"):
            for other in (None, "", " ", "different"):
                entries = [row("星 の 光", "secret"), row(variant, other)]
                for ordered in (entries, entries[::-1]):
                    with self.assertRaises(EditError) as caught:
                        ocr_patch.translation_table(ordered, screen_keys=True)
                    self.assertEqual(caught.exception.current, {
                        "reason": "ocr_spacing", "id": key("星の光")[:12], "first": 1, "second": 2,
                    })
                    self.assertNotIn("secret", str(caught.exception))
                    self.assertNotIn("星", str(caught.exception))

    def test_exact_v1_wire_bytes_whitespace_and_equal_source_translation(self):
        whitespace = ("\t\n\v\f\r \x85\xa0\u1680" + "".join(chr(i) for i in range(0x2000, 0x200C))
                      + "\u2028\u2029\u202f\u205f\u3000\ufeff")
        target = "  日本語\t🌐\r\nWitaj świecie  "
        self.assertEqual(
            ocr_patch.translation_table([
                (key("a part"), whitespace + "a" + whitespace + "part" + whitespace, target),
                row("a part", target), row("apart", "apart"),
                row("A", None), row("B", ""), row("C", whitespace),
            ]),
            b"ScriptNekoOCR/1\n" + key("a part").encode() + b"\t" + b64encode(target.encode())
            + b"\n" + key("apart").encode() + b"\tYXBhcnQ=\n",
        )

    def test_no_case_or_unicode_normalization_and_conflicts_are_closed(self):
        self.assertEqual(len(ocr_patch.translation_table([
            row("e", "1"), row("E", "2"), row("é", "3"), row("e\u0301", "4"),
        ]).splitlines()), 5)
        for entries in (
            [row("private", "A"), row("private", "B")],
            [(key("old"), "private", "new")],
            [row("\x00", "private")], [row("private", "\x7f")],
            [row("private", "\x9f")], [row("private", "\ud800")],
            [row("", "private")], [row(" ", "private")],
        ):
            with self.subTest(entries=entries), self.assertRaises(EditError) as raised:
                ocr_patch.translation_table(entries)
            self.assertEqual(raised.exception.code, "conflict")
            self.assertNotIn("private", str(raised.exception))

    def test_utf8_entry_count_and_exact_table_byte_limits(self):
        wide = "🌐" * 4096
        exact = [row(wide, wide)]
        result = ocr_patch.translation_table(exact)
        for entries in ([row(wide + "!", "ok")], [row("ok", wide + "!")]):
            with self.assertRaises(EditError) as raised:
                ocr_patch.translation_table(entries)
            self.assertEqual(raised.exception.code, "too_large")
        with patch.object(ocr_patch, "MAX_ENTRIES", 1), patch.object(
            ocr_patch, "MAX_TABLE_BYTES", len(result)
        ):
            self.assertEqual(ocr_patch.translation_table(exact), result)
            with self.assertRaises(EditError) as raised:
                ocr_patch.translation_table(exact * 2)
            self.assertEqual(raised.exception.code, "too_large")
        with patch.object(ocr_patch, "MAX_TABLE_BYTES", len(result) - 1):
            with self.assertRaises(EditError) as raised:
                ocr_patch.translation_table(exact)
            self.assertEqual(raised.exception.code, "too_large")


class OcrExportTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.actor = Actor(user_id=1)
        self.project = fixture.project_id()
        self.root = self.runtime.paths.projects / "Fixture"
        self.runtime.recipes.execute(1, {"operation_id": uuid4().hex, "revision": None, "recipe": RECIPE})
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"templates": [RECIPE["name"], "fixture"]}
        )
        self.admin, self.member, self.guest = [self.runtime.app.test_client() for _ in range(3)]
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.runtime.projects.assign(1, self.project, 2)
        self.url = fixture.export_url("Fixture", "ocr")
        self.default = "nested/Chapter.OCR.JSON"
        # Tiny local stand-ins exercise real file handles and integrity checks.
        folder = self.root.parent.parent / "test-runtime"
        self.resources = {}
        for name in PLAYER:
            path = folder / (name if name == "LICENSE" else "static/runtime/ocr-player/" + name)
            path.parent.mkdir(parents=True, exist_ok=True)
            data = ("Test asset " + name).encode()
            self.resources[name] = sha256(data).hexdigest()
            path.write_bytes(data)
        self.enterContext(patch.object(ocr_export, "application_root", return_value=folder))
        self.enterContext(patch.object(ocr_export, "_resources", return_value=self.resources))

    def capture(self, *lines, filename=None):
        filename = filename or self.default
        path = self.root / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"entries": [
            {"id": key(text), "text": text} for text in lines
        ]}), encoding="utf-8")
        plan = self.runtime.transfers.preview(
            self.actor, self.project, {"source_key": filename},
            RECIPE["name"] if filename.lower().endswith(".ocr.json") else "fixture",
        )
        if plan["id"] is not None:
            self.runtime.transfers.apply(self.actor, self.project, plan["id"], {
                c["key"]: "keep" if c["kind"] == "missing" else "import" for c in plan["changes"]
            })
        return plan

    def save(self, source, target, filename=None):
        entry = next(e for e in self.runtime.editing.entries(self.project)
                     if e["unit_id"] == key(source) and e["file_key"] == (filename or self.default))
        self.runtime.edits.update_entry(self.actor, self.project, entry["document_id"], entry["id"], {
            "changes": {"target_text": target}, "expected_revision": entry["revision"],
            "operation_id": uuid4().hex,
        })

    def download(self, client):
        with client.get(self.url) as response:
            self.assertEqual(response.status_code, 200, response.data[:300])
            self.assertEqual(response.mimetype, "application/zip")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn("Fixture_ocr.zip", response.headers["Content-Disposition"])
            with ZipFile(BytesIO(response.data)) as archive:
                self.assertEqual(set(archive.namelist()), PLAYER | {"translation.snocr", "README.txt"})
                for name, digest in self.resources.items():
                    self.assertEqual(sha256(archive.read(name)).hexdigest(), digest)
                data = archive.read("translation.snocr")
        self.assertTrue(data.endswith(b"\n"))
        header, *lines = data.splitlines()
        self.assertEqual(header, b"ScriptNekoOCR/1")
        result = {}
        for line in lines:
            identity, encoded = line.split(b"\t")
            self.assertNotIn(identity.decode(), result)
            result[identity.decode()] = b64decode(encoded, validate=True).decode()
        return result

    def test_real_recipe_edits_reimport_omits_fallback_absent_and_unrelated_files(self):
        lines = ("こんばんは", "Untranslated", "Blank", "Retired")
        self.assertEqual(self.capture(*lines)["recipe_name"], RECIPE["name"])
        self.save(lines[0], "Dobry wieczór")
        self.save("Blank", "")
        self.save("Retired", "Old line")
        self.capture("Private source", filename="other.json")
        self.save("Private source", "Private target", filename="other.json")
        (self.root / "output" / "secret.ocr.json").write_text("private")
        self.assertEqual(self.download(self.member), {
            key(lines[0]): "Dobry wieczór", key("Retired"): "Old line",
        })
        self.assertFalse(self.capture(*lines)["changes"])
        self.capture(*lines[:-1], "More")
        self.save("More", "Więcej")
        self.save(lines[0], "Witaj!")
        self.assertEqual(self.download(self.admin), {key(lines[0]): "Witaj!", key("More"): "Więcej"})
        self.assertFalse(self.capture(*lines[:-1], "More")["changes"])

    def test_active_untranslated_variant_blocks_export_but_not_retired_variant(self):
        self.capture("星 の 光", "星の光")
        self.save("星 の 光", "Starlight")
        with self.admin.get(self.url) as response:
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.json["current"], {
                "reason": "ocr_spacing", "id": key("星の光")[:12], "first": 1, "second": 2,
            })
            self.assertNotIn("Starlight", response.get_data(as_text=True))
        self.save("星の光", "Starlight")
        expected = {key("星 の 光"): "Starlight", key("星の光"): "Starlight"}
        self.assertEqual(self.download(self.admin), expected)
        self.save("星の光", "Other")
        self.capture("星 の 光")
        self.assertEqual(self.download(self.admin), expected)

    def enable_direct(self):
        self.runtime.recipes.execute(1, {"operation_id": uuid4().hex, "revision": None, "recipe": DIRECT})
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"templates": [DIRECT["name"]]}
        )

    def direct_preview(self, *pairs):
        path = self.root / self.default
        path.parent.mkdir(parents=True, exist_ok=True)
        rows = [{"id": key(text), "text": text} | ({} if target is None else {"translation": target})
                for text, target in pairs]
        path.write_text(json.dumps({"entries": rows}, ensure_ascii=False), encoding="utf-8")
        return self.runtime.transfers.preview(
            self.actor, self.project, {"source_key": self.default}, DIRECT["name"]
        )

    def review(self, plan, choice="import"):
        self.runtime.transfers.apply(self.actor, self.project, plan["id"], {
            c["key"]: choice for c in plan["changes"]
        })

    def test_direct_import_keeps_originals_and_missing_targets_in_new_and_legacy_recordings(self):
        self.enable_direct()
        original, translated = "こんばんは", "Dobry wieczór!\r\n星 🌐"
        blank, old = "No translation yet", "Captured earlier"
        self.review(self.direct_preview((old, None)))
        self.assertEqual(self.admin.get(self.url).status_code, 404)
        data = ((old, None), (original, translated), (blank, None), ("OK", "OK"))
        self.review(self.direct_preview(*data))
        self.assertEqual(self.download(self.admin), {key(original): translated, key("OK"): "OK"})
        self.save(old, "Już gotowe")
        self.assertFalse(self.direct_preview(*data)["changes"])
        self.assertEqual(self.download(self.admin), {
            key(original): translated, key(old): "Już gotowe", key("OK"): "OK",
        })
        output = json.loads((self.root / "output" / self.default).read_bytes())["entries"]
        self.assertEqual([(r["text"], r.get("translation")) for r in output],
                         [(old, "Już gotowe"), *data[1:]])

    def test_new_recording_translation_is_reviewable_even_after_web_edits(self):
        self.enable_direct()
        line, other = "左へ", "後で"
        first = ((line, "Pierwsza wersja"), (other, None))
        self.review(self.direct_preview(*first))
        self.save(other, "Później")
        self.save(line, "Wersja z edytora")
        self.assertFalse(self.direct_preview(*first)["changes"])

        def manual_review():
            return self.runtime.document_imports.preview(
                self.actor, self.project, {"source_key": self.default}
            )["plan"]["changes"]

        self.assertFalse(manual_review())
        # A ZIP may have exactly the same bytes as local output, with
        # its own more recent projection stamp.
        for kind in ("edited", "output"):
            stream, _ = self.runtime.project_exports.build(self.actor, self.project, kind)
            with stream, ZipFile(stream) as archive:
                self.assertEqual(archive.read(self.default), (self.root / "output" / self.default).read_bytes())

        updated = ((line, "Z okna OCR"), (other, None))
        plan = self.direct_preview(*updated)
        self.assertEqual([(c["kind"], c["incoming"]["target"], c["current"]["target_text"])
                          for c in plan["changes"]], [("target_changed", "Z okna OCR", "Wersja z edytora")])
        self.review(plan, "keep")
        self.assertFalse(self.direct_preview(*updated)["changes"])
        self.assertEqual([c["incoming"]["target"] for c in manual_review()], ["Z okna OCR"])
        self.assertEqual(self.download(self.member)[key(line)], "Wersja z edytora")

        final = ((line, "W lewo"), (other, None))
        self.review(self.direct_preview(*final))
        self.assertFalse(self.direct_preview(*final)["changes"])
        self.assertFalse(manual_review())
        self.save(other, "Potem")
        self.assertFalse(self.direct_preview(*final)["changes"])
        self.assertEqual(self.download(self.member), {key(line): "W lewo", key(other): "Potem"})

        # A manually modified output still requires the ordinary review.
        path = self.root / "output" / self.default
        output = json.loads(path.read_bytes())
        output["entries"][0]["translation"] = "Przekład z pliku"
        path.write_text(json.dumps(output), encoding="utf-8")
        plan = self.direct_preview(*final)
        self.assertEqual([c["incoming"]["target"] for c in plan["changes"]], ["Przekład z pliku"])
        self.assertEqual(self.download(self.member)[key(line)], "W lewo")

    def test_empty_incomplete_duplicates_and_cross_document_conflicts(self):
        self.assertEqual(self.admin.get(self.url).status_code, 404)
        for path in ("a.ocr.json", "b.ocr.json"):
            self.capture("Hello", filename=path)
            self.save("Hello", "Cześć", filename=path)
        self.assertEqual(self.download(self.admin), {key("Hello"): "Cześć"})
        self.save("Hello", "Hej", filename="b.ocr.json")
        response = self.admin.get(self.url)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json["current"], {"reason": "ocr_duplicate", "id": key("Hello")[:12]})
        self.assertNotIn("Cześć", response.json["error"])
        self.save("Hello", "", filename="a.ocr.json")
        self.save("Hello", "\t", filename="b.ocr.json")
        self.assertEqual(self.admin.get(self.url).status_code, 404)
        self.save("Hello", "あ" * 5500, filename="a.ocr.json")
        self.assertEqual(self.admin.get(self.url).status_code, 413)

    def test_guest_disabled_download_policy_and_revocation_during_zip(self):
        self.capture("Hello")
        self.save("Hello", "Cześć")
        fixture.set_guest_policy("Fixture", allow_guest_edit=True, download_allow_guest=True,
                                 download_allow_user=False)
        self.assertEqual(self.guest.get(self.url).status_code, 401)
        self.assertEqual(self.member.get(self.url).status_code, 403)
        self.assertEqual(self.admin.get(self.url + "?folder=other").status_code, 400)
        self.assertEqual(self.download(self.admin), {key("Hello"): "Cześć"})
        fixture.set_guest_policy("Fixture", download_allow_user=True)
        original = self.runtime.project_exports.archive.build
        spools = []

        def revoke(*args):
            spools.append(original(*args))
            self.runtime.projects.assign(1, self.project, 2, remove=True)
            return spools[-1]

        with patch.object(self.runtime.project_exports.archive, "build", side_effect=revoke):
            self.assertEqual(self.member.get(self.url).status_code, 403)
        self.assertTrue(spools[0].closed)

    def test_player_and_model_integrity_errors_never_return_partial_zip(self):
        self.capture("Hello")
        self.save("Hello", "Cześć")
        for name in PLAYER:
            old = self.resources[name]
            self.resources[name] = "0" * 64
            with self.subTest(name=name):
                response = self.admin.get(self.url)
                self.assertEqual(response.status_code, 503)
                self.assertTrue(response.is_json)
            self.resources[name] = old

    def test_api_identifies_invalid_capture_and_control_chars_without_sharing_text(self):
        from jsonschema import Draft202012Validator
        schema = json.loads((application_root() / "schemas/project-exports.openapi.json").read_bytes())
        validate = Draft202012Validator(schema["components"]["schemas"]["Error"]).validate
        self.capture("Private source")
        self.save("Private source", "Private target\x07")
        bad_text = self.admin.get(self.url)
        validate(bad_text.json)
        self.assertEqual(bad_text.status_code, 409)
        self.assertEqual(bad_text.json["current"], {"reason": "ocr_text"})
        self.assertNotIn(b"Private", bad_text.data)
        self.save("Private source", "Valid target")
        # A hand-edited recording changed the source but reused its digest.
        (self.root / self.default).write_text(json.dumps({"entries": [
            {"id": key("Private source"), "text": "Replacement source"}
        ]}), encoding="utf-8")
        plan = self.runtime.transfers.preview(
            self.actor, self.project, {"source_key": self.default}, RECIPE["name"]
        )
        self.runtime.transfers.apply(self.actor, self.project, plan["id"], {
            c["key"]: "import" for c in plan["changes"]
        })
        bad_id = self.admin.get(self.url)
        validate(bad_id.json)
        self.assertEqual(bad_id.status_code, 409)
        self.assertEqual(bad_id.json["current"], {"reason": "ocr_id"})
        self.assertNotIn(b"Replacement", bad_id.data)


class BundledPlayerTests(TestCase):
    def test_release_assets_are_pinned_to_the_actual_applied_bytes(self):
        resources = ocr_export._resources()
        self.assertEqual(set(resources), PLAYER)
        spool = BytesIO()
        ocr_export.write_patch(spool, ocr_patch.translation_table([row("Hello", "Hej")]),
                               9, 64 * 1024**2, 1024**3)
        with ZipFile(spool) as archive:
            for name in PLAYER:
                path = "LICENSE" if name == "LICENSE" else "static/runtime/ocr-player/" + name
                self.assertEqual(archive.read(name), (application_root() / path).read_bytes())
            with ZipFile(BytesIO(archive.read("ScriptNekoOCR-source.zip"))) as source:
                self.assertIsNone(source.testzip())
