"""Owned closed fixtures exercise fail-closed release gates without launching code."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import release_materials as gate  # noqa: E402
import build_release  # noqa: E402


def frozen(entries):
    data, table = bytearray(), bytearray()
    for name, raw in entries:
        packed = zlib.compress(raw)
        encoded = name.encode() + b"\0"
        table.extend(struct.pack("!IIIIBc", 18 + len(encoded), len(data), len(packed),
                                 len(raw), 1, b"b") + encoded)
        data.extend(packed)
    cookie = struct.pack("!8sIIII64s", b"MEI\014\013\012\013\016",
                         len(data) + len(table) + 88, len(data), len(table), 314,
                         b"python314.dll")
    return b"MZ-owned-synthetic-fixture" + data + table + cookie


def evidence(raw):
    return {"size": len(raw), "sha256": gate.digest(raw)}


class ReleaseMaterialsTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="owned-release-materials-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.vendor = patch.object(gate.vendor_sources, "verify", return_value=[
            {"name": name, "version": "fixture"} for name in sorted(gate.vendor_sources.COMPONENT_NAMES)])
        self.vendor_mock = self.vendor.start()
        self.addCleanup(self.vendor.stop)
        for name in gate.REQUIRED:
            self.write(name, b"Owned fixture material\n")
        self.write("LICENSE", (ROOT / "LICENSE").read_bytes())
        self.write("pyproject.toml", b'[project]\nname="scriptneko"\nversion="1.0"\n'
                   b'license="GPL-3.0-only"\ndependencies=["safe==1"]\n'
                   b'[dependency-groups]\ndev=["xlrd==2.0.2", "xlwt==1.3.0"]\n')
        self.write("uv.lock", b'[[package]]\nname="scriptneko"\nversion="1.0"\n'
                   b'dependencies=[{name="safe"}]\n[package.dev-dependencies]\n'
                   b'dev=[{name="xlrd"},{name="xlwt"}]\n'
                   b'[[package]]\nname="safe"\nversion="1"\n'
                   b'[[package]]\nname="xlrd"\nversion="2.0.2"\n'
                   b'[[package]]\nname="xlwt"\nversion="1.3.0"\n')
        self.write("requirements.txt", b"safe==1\n")
        image = b"owned synthetic image bytes"
        self.write("appearance/neko/fixture.png", image)
        self.json("docs/licenses/assets.json", {"schema_version": 1, "license": "GPL-3.0-only",
                  "evidence_kind": "project-owner-statement", "recorded_date": "2026-10-23",
                  "statement": "Owned synthetic test fixture", "assets": [{
                      "path": "appearance/neko/fixture.png", "bytes": len(image), "sha256": gate.digest(image)}]})
        components = []
        for name in sorted(gate.vendor_sources.COMPONENT_NAMES):
            components.append({"name": name, "source": {"file": name + "-source.tgz"},
                               "distribution": {"file": name + "-npm.tgz"},
                               "bundle": {"destination": "static/" + name + ".js"},
                               "notice": {"destination": "docs/licenses/" + name + ".md"}})
            for suffix in ("source", "npm"):
                self.write("tools/vendor/browser-sources/" + name + "-" + suffix + ".tgz", b"fixture")
            self.write("static/" + name + ".js", b"fixture")
            self.write("docs/licenses/" + name + ".md", b"fixture notice")
        self.json("tools/vendor/browser-sources/manifest.json", {"components": components})
        self.source_names = ("LICENSE", "LICENSING.md", "src/scriptneko/game_patches/__init__.py",
                             "src/scriptneko/game_patches/source_delivery.py", "tools/build_game_patcher.py")
        self.write("src/scriptneko/game_patches/__init__.py", b'RUNTIME_VERSION="1.5.0"\n')
        self.write("src/scriptneko/game_patches/source_delivery.py",
                   ("SOURCE_FILES=" + repr(self.source_names) + "\n").encode())
        self.write("tools/build_game_patcher.py", b"# Synthetic build recipe\n")
        self.notices = b"owned fixture and dependency notices"
        self.source_zip = self.make_source()
        self.write(gate.PATCHER_DIRECTORY + "ScriptNekoPatcher-source.zip", self.source_zip)
        manifest = self.source_manifest
        meta = {"format": 1, "runtime_version": "1.5.0", **evidence(self.source_zip)}
        executable = frozen([("scriptneko-source\\ScriptNekoPatcher-source.zip", self.source_zip),
                             ("scriptneko-source\\source.json", json.dumps(meta).encode())])
        self.write(gate.PATCHER_DIRECTORY + "ScriptNekoPatcher.exe", executable)
        self.write(gate.PATCHER_DIRECTORY + "THIRD_PARTY_LICENSES.txt", self.notices)
        self.receipt = {"schema_version": 1, "runtime_version": "1.5.0", "platform": "windows-x86_64",
                        "executable": "ScriptNekoPatcher.exe", **evidence(executable),
                        "source_bundle": "ScriptNekoPatcher-source.zip",
                        "source_bundle_size": len(self.source_zip), "source_bundle_sha256": gate.digest(self.source_zip),
                        "source_fingerprint": manifest["source_fingerprint"], "license_size": len(self.notices),
                        "license_sha256": gate.digest(self.notices)}
        self.json(gate.PATCHER_DIRECTORY + "runtime.json", self.receipt)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def json(self, name, value):
        self.write(name, json.dumps(value).encode())

    def hashes(self):
        return {path.relative_to(self.root).as_posix(): gate.digest(path.read_bytes())
                for path in self.root.rglob("*") if path.is_file() and path.suffix != ".outzip"}

    def make_source(self):
        files = {name: (self.root / name).read_bytes() for name in self.source_names}
        files["THIRD_PARTY_LICENSES.txt"] = self.notices
        digest = gate.hashlib.sha256()
        for name in sorted(self.source_names):
            digest.update(name.encode() + b"\0" + gate.hashlib.sha256(files[name]).digest() + b"\n")
        self.source_manifest = {"format": 1, "runtime_version": "1.5.0",
                                "source_fingerprint": digest.hexdigest(),
                                "files": {name: evidence(raw) for name, raw in files.items()}}
        files["SOURCE_MANIFEST.json"] = json.dumps(self.source_manifest).encode()
        buffer = BytesIO()
        with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
            for name, raw in files.items():
                archive.writestr(name, raw)
        return buffer.getvalue()

    def test_closed_fixture_reports_facts_and_keeps_development_oracles_out_of_runtime(self):
        result = gate.verify(self.root, self.hashes())
        self.vendor_mock.assert_called_once_with(self.root)
        self.assertEqual(result["runtime_dependency_selection"]["packages"], ["safe"])
        self.assertEqual(result["application"]["instructions"], "SOURCE.txt")
        self.assertIn("embedded", result["patcher"]["delivery"])
        self.assertIn("not legal clearance", result["verification_scope"])
        self.assertNotIn("legal_cleared", result)

    def test_allowlist_omission_fails_even_if_file_exists_on_developer_disk(self):
        hashes = self.hashes()
        hashes.pop("tools/vendor/browser-sources/papaparse-source.tgz")
        with self.assertRaisesRegex(ValueError, "not allowlisted"):
            gate.verify(self.root, hashes)

    def test_new_image_bytes_cannot_reuse_the_old_owner_statement(self):
        self.write("appearance/neko/fixture.png", b"different image")
        with self.assertRaisesRegex(ValueError, "updated provenance"):
            gate.verify(self.root, self.hashes())

    def test_registered_vector_and_native_icon_assets_can_ship_with_theme_pngs(self):
        record = json.loads((self.root / "docs/licenses/assets.json").read_text())
        for name in ("appearance/neko/brand.svg", "tools/launcher_assets/brand.ico",
                     "tools/launcher_assets/mascot.png"):
            raw = b"owned synthetic branding asset"
            self.write(name, raw)
            record["assets"].append({"path": name, "bytes": len(raw), "sha256": gate.digest(raw)})
        self.json("docs/licenses/assets.json", record)
        self.assertIsNotNone(gate.verify(self.root, self.hashes()))

    def test_unregistered_theme_or_launcher_images_cannot_ship(self):
        for name in ("appearance/neko/new.svg", "examples/themes/new/banner.jpg",
                     "tools/launcher_assets/new.ico", "tools/launcher_assets/new.png"):
            with self.subTest(name=name):
                self.write(name, b"unreviewed branding asset")
                with self.assertRaisesRegex(ValueError, "asset set differs"):
                    gate.verify(self.root, self.hashes())
                (self.root / name).unlink()

    def test_stale_or_tampered_patch_source_is_rejected(self):
        self.write("tools/build_game_patcher.py", b"# changed source after frozen build\n")
        with self.assertRaisesRegex(ValueError, "stale relative"):
            gate.verify(self.root, self.hashes())

    def test_rehashed_unknown_source_zip_member_cannot_expand_the_source_closure(self):
        output = BytesIO()
        with ZipFile(BytesIO(self.source_zip)) as original, ZipFile(output, "w", ZIP_DEFLATED) as changed:
            for name in original.namelist():
                changed.writestr(name, original.read(name))
            changed.writestr("unexpected-game-file.bin", b"must not ship")
        raw = output.getvalue()
        self.write(gate.PATCHER_DIRECTORY + "ScriptNekoPatcher-source.zip", raw)
        self.receipt.update(source_bundle_size=len(raw), source_bundle_sha256=gate.digest(raw))
        self.json(gate.PATCHER_DIRECTORY + "runtime.json", self.receipt)
        with self.assertRaisesRegex(ValueError, "explicit closure"):
            gate.verify(self.root, self.hashes())

    def test_runtime_dependency_or_export_reintroductions_are_rejected(self):
        for mode in ("dependency", "export", "import"):
            with self.subTest(mode=mode):
                if mode == "dependency":
                    project = {"project": {"name": "scriptneko", "dependencies": ["safe"]}}
                    lock = {"package": [{"name": "scriptneko", "dependencies": [{"name": "safe"}]},
                                        {"name": "safe", "dependencies": [{"name": "fmod_toolkit"}]},
                                        {"name": "fmod-toolkit"}]}
                    with self.assertRaisesRegex(ValueError, "Disallowed runtime dependency"):
                        gate.runtime_dependencies(project, lock)
                elif mode == "export":
                    self.write("requirements.txt", b"xlrd==2.0.2\n")
                    with self.assertRaisesRegex(ValueError, "production requirements"):
                        gate.verify(self.root, self.hashes())
                    self.write("requirements.txt", b"safe==1\n")
                else:
                    self.write("src/accidental_import.py", b"import xlrd\n")
                    with self.assertRaisesRegex(ValueError, "runtime import"):
                        gate.verify(self.root, self.hashes())

    def test_frozen_resources_never_execute_code_and_reject_duplicates_or_inflation(self):
        self.assertEqual(gate.frozen_resources(frozen([("source", b"owned")]), {"source": 5}),
                         {"source": b"owned"})
        for executable in (frozen([("source", b"x"), ("source", b"y")]),
                           frozen([("source", b"x" * 1024)]), b"not an executable"):
            with self.subTest(length=len(executable)), self.assertRaises(ValueError):
                gate.frozen_resources(executable, {"source": 5})

    def test_release_manifest_contains_verified_source_delivery_and_packaging_is_stable(self):
        files = sorted(self.hashes())
        self.json("source-manifest.json", {"files": files, "trees": {}})
        one, two = self.root / "one.outzip", self.root / "two.outzip"
        build_release.build(one, self.root, layout='source')
        build_release.build(two, self.root, layout='source')
        self.assertEqual(one.read_bytes(), two.read_bytes())
        with ZipFile(one) as archive:
            manifest = json.loads(archive.read("RELEASE.json"))
            self.assertEqual(manifest["source_delivery"]["patcher"]["source_sha256"], gate.digest(self.source_zip))
            self.assertEqual(archive.read("SOURCE.txt"), (self.root / "SOURCE.txt").read_bytes())


class LiteralDeclarationTests(unittest.TestCase):
    def test_optional_dependencies_bind_both_revisions_to_a_reviewed_installer(self):
        import patcher_companion_release_check as companion

        key = companion.COMPANION_PINS
        raw = (ROOT / key).read_bytes()
        hashes = {key: gate.digest(raw)}
        def read(name, limit):
            self.assertEqual(name, key)
            self.assertLessEqual(len(raw), limit)
            return raw
        fingerprint = 'c1e2ee8fe34930955fe13c8d675f22154c6c04d2d3ed99995939866519ac0674'
        pairs = companion._reviewed_dependencies(hashes, read, fingerprint)
        gui = 'src/scriptneko/game_patches/runtime_gui.py'
        self.assertEqual(set(pairs), {
            'src/scriptneko/game_library/paths.py', 'docs/licenses/assets.json', gui,
            'src/scriptneko/game_application/native.py', 'tools/build_game_patcher.py',
            'src/scriptneko/game_patches/errors.py', 'src/scriptneko/game_patches/runtime_strings.py',
        })
        for path, (frozen, host) in pairs.items():
            with self.subTest(path=path):
                current = (ROOT / path).read_bytes()
                self.assertEqual(host, (len(current), gate.digest(current)))
                self.assertNotEqual(frozen, host)
        self.assertEqual(companion._reviewed_dependencies(hashes, read, '0' * 64), {})
        self.assertEqual(companion._reviewed_dependencies({}, read, fingerprint), {})
        with self.assertRaisesRegex(ValueError, 'Unreviewed'):
            companion._reviewed_dependencies(hashes, lambda *_: raw + b' ', fingerprint)
        name = 'src/scriptneko/game_library/paths.py'
        matches = companion._matches_dependency
        synthetic = {name: ((3, gate.digest(b'old')), (3, gate.digest(b'new')))}
        self.assertTrue(matches(synthetic, name, b'old', b'new'))
        for before, after in ((b'old', b'old'), (b'new', b'new'), (b'Old', b'new'), (b'old', b'New')):
            self.assertFalse(matches(synthetic, name, before, after))
        self.assertFalse(matches(synthetic, 'another.py', b'old', b'new'))
        self.assertTrue(matches(synthetic, 'another.py', b'old', b'old'))

    def test_shared_artwork_tuple_is_resolved_without_importing_source(self):
        raw=b"raise RuntimeError('must not execute')\nBRAND_FILES=('icon.ico','icon.png')\nSOURCE_FILES=('LICENSE',*BRAND_FILES,'builder.py')\n"
        self.assertEqual(gate._constants(raw)['SOURCE_FILES'],('LICENSE','icon.ico','icon.png','builder.py'))
        actual=gate._constants((ROOT/'src/scriptneko/game_patches/source_delivery.py').read_bytes())
        self.assertIn('tools/launcher_assets/scriptneko.ico',actual['SOURCE_FILES'])
        self.assertIn('tools/launcher_assets/scriptneko-icon.png',actual['SOURCE_FILES'])

    def test_resource_expansion_rejects_executable_or_unknown_expressions(self):
        for value in ("*missing", "*load_files()", "*module.files", "*(name for name in [])", "*('x',)"):
            with self.subTest(value=value):
                self.assertNotIn('SOURCE_FILES',gate._constants(('SOURCE_FILES=("LICENSE",'+value+',)\n').encode()))
        self.assertNotIn('SOURCE_FILES',gate._constants(b'BRAND_FILES=["x"]\nSOURCE_FILES=(*BRAND_FILES,)'))


if __name__ == "__main__":
    unittest.main()
