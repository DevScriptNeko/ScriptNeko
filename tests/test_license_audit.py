# SPDX-License-Identifier: GPL-3.0-only
"""Owned fixtures verify the audit's evidence boundaries and full-byte coverage."""
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
spec = importlib.util.spec_from_file_location("license_audit_under_test", TOOLS / "license_audit.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class LicenseAuditTests(unittest.TestCase):
    def fixture(self, root):
        (root / "LICENSE").write_text("Owned fixture GPL text", "utf-8")
        (root / "LICENSING.md").write_text("Owned fixture scope", "utf-8")
        (root / "owned.py").write_bytes(b"# fixture\n" + b" " * 70000 + b"# SPDX-License-Identifier: GPL-3.0-only\n")
        (root / "source-manifest.json").write_text(json.dumps({"files": ["owned.py", "LICENSE"], "trees": {}}), "utf-8")

    def test_full_tail_scanned_and_hashes_exact(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.fixture(root)
            records = audit.scan_sources(root)
            item = next(item for item in records if item["path"] == "owned.py")
            self.assertEqual(item["license_indicators"]["spdx"], 1)
            self.assertEqual(item["sha256"], audit.digest((root / "owned.py").read_bytes()))
            self.assertEqual(item["read_scope"], "all bytes")
            self.assertFalse(item["manual_ownership_verified"])

    def test_component_exception_and_unverified_art(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "plugins" / "owned"
            directory.mkdir(parents=True)
            (directory / "LICENSE").write_text("Permission is hereby granted, free of charge", "utf-8")
            kind, terms, evidence, _ = audit.classify(root, Path("plugins/owned/plugin.py"))
            self.assertEqual((kind, terms, evidence), ("explicit component exception", "MIT", "plugins/owned/LICENSE"))
            self.assertEqual(audit.classify(root, Path("appearance/fixture/image.png"))[1], "UNVERIFIED")

    def test_excluded_payload_is_metadata_only(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "reference"
            directory.mkdir()
            (directory / "private.bin").write_bytes(b"owned fixture not for report")
            records = audit.metadata_only_exclusions(root, set())
            self.assertEqual(len(records), 1)
            self.assertFalse(records[0]["content_read"])
            self.assertEqual(records[0]["files"], 1)
            self.assertNotIn("private.bin", json.dumps(records))

    def test_artwork_statement_only_applies_to_the_exact_recorded_bytes(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'docs/licenses').mkdir(parents=True)
            (root / 'owned.png').write_bytes(b'owned synthetic image fixture')
            item = {'path': 'owned.png', 'bytes': 29, 'sha256': audit.digest((root / 'owned.png').read_bytes())}
            item['bytes'] = (root / 'owned.png').stat().st_size
            (root / 'docs/licenses/assets.json').write_text(json.dumps({'schema_version': 1,
                'evidence_kind': 'project-owner-statement', 'license': 'GPL-3.0-only', 'assets': [item]}))
            self.assertEqual(audit.classify(root, Path('owned.png'))[0], 'owner-recorded project artwork')
            (root / 'owned.png').write_bytes(b'a different image')
            self.assertEqual(audit.classify(root, Path('owned.png'))[1], 'UNVERIFIED')

    def test_versioned_linux_native_libraries_are_hashed(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            names = ['module.so', 'libfixture.so.1.2', 'fixture.dll', 'ignore.so.txt']
            for name in names:
                (root / name).write_bytes(b'owned synthetic binary fixture')
            distribution = SimpleNamespace(files=[Path(name) for name in names], locate_file=lambda item: root / item)
            self.assertEqual({item['path'] for item in audit.native_artifacts(distribution)}, set(names[:3]))

    def test_output_outside_artifacts_refused_before_read(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(ValueError):
                audit.audit(root / "public-output", root)

    def test_release_contains_project_terms_and_actual_local_font_notice(self):
        root = TOOLS.parent
        included = {path.relative_to(root).as_posix() for path in audit.source_files(root)}
        required = {"LICENSE", "LICENSING.md", "THIRD_PARTY.md",
                    "appearance/neko/InterVariable.woff2", "appearance/neko/Inter-LICENSE.txt"}
        self.assertLessEqual(required, included)
        self.assertIn("SIL OPEN FONT LICENSE", (root / "appearance/neko/Inter-LICENSE.txt").read_text("utf-8"))
        self.assertIn("InterVariable.woff2", (root / "appearance/neko/theme.css").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
