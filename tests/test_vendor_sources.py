"""Browser releases must carry actual editable source and match their shipped bytes."""
from __future__ import annotations

import io
import json
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import vendor_sources  # noqa: E402


class BrowserSourceTests(unittest.TestCase):
    def test_current_sources_notices_and_browser_bundles_verify_without_network(self):
        with patch.object(vendor_sources, "urlopen", side_effect=AssertionError("No network")):
            result = vendor_sources.verify()
        self.assertEqual({row["name"] for row in result},
                         {"socket.io-client", "papaparse", "js-sha256"})
        self.assertTrue(all(row["preferred_source_files"] > 10 for row in result))

    def fixture(self, directory: str) -> tuple[Path, dict]:
        root = Path(directory)
        manifest = json.loads((vendor_sources.ROOT / vendor_sources.DIRECTORY /
                              "manifest.json").read_text())
        component = manifest["components"][2]
        folder = root / vendor_sources.DIRECTORY
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(json.dumps(manifest))
        (root / "package.json").write_text(json.dumps({"devDependencies": {
            item["name"]: item["version"] for item in manifest["components"]}}))
        for item in manifest["components"]:
            for kind in ("source", "distribution"):
                name = item[kind]["file"]
                shutil.copyfile(vendor_sources.ROOT / vendor_sources.DIRECTORY / name,
                                folder / name)
            records = [item[kind] for kind in ("bundle", "notice")]
            records.extend(item.get("additional_bundles", []))
            for record in records:
                name = record["destination"]
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(vendor_sources.ROOT / name, root / name)
        return root, component

    def test_changed_bundle_or_missing_notice_is_rejected(self):
        for target in ("bundle", "notice"):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as directory:
                root, component = self.fixture(directory)
                path = root / component[target]["destination"]
                path.write_bytes(path.read_bytes() + b"\nchanged")
                with self.assertRaisesRegex(ValueError, f"Shipped {target} differs"):
                    vendor_sources.verify(root)
        with tempfile.TemporaryDirectory() as directory:
            root, _ = self.fixture(directory)
            path = root / "static/socket.io.esm.min.js"
            path.write_bytes(path.read_bytes() + b"\nchanged")
            with self.assertRaisesRegex(ValueError, "Shipped bundle differs"):
                vendor_sources.verify(root)

    def test_truncated_source_is_rejected_before_tar_is_read(self):
        with tempfile.TemporaryDirectory() as directory:
            root, component = self.fixture(directory)
            path = root / vendor_sources.DIRECTORY / component["source"]["file"]
            path.write_bytes(path.read_bytes()[:-1])
            with self.assertRaisesRegex(ValueError, "archive integrity failed"):
                vendor_sources.verify(root)

    def test_missing_archive_does_not_trigger_download_without_explicit_flag(self):
        with tempfile.TemporaryDirectory() as directory:
            root, component = self.fixture(directory)
            (root / vendor_sources.DIRECTORY / component["source"]["file"]).unlink()
            with patch.object(vendor_sources, "urlopen", side_effect=AssertionError("No network")):
                with self.assertRaises(FileNotFoundError):
                    vendor_sources.verify(root)

    def test_source_inventory_cannot_silently_drop_a_shipped_library(self):
        with tempfile.TemporaryDirectory() as directory:
            root, _ = self.fixture(directory)
            path = root / vendor_sources.DIRECTORY / "manifest.json"
            manifest = json.loads(path.read_text())
            manifest["components"].pop()
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "all three shipped libraries"):
                vendor_sources.verify(root)

    def test_archive_reader_rejects_unsafe_paths_and_links(self):
        for name, link in (("../escape", False), ("package/../escape", False),
                           ("package/link", True)):
            with self.subTest(name=name):
                buffer = io.BytesIO()
                with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
                    member = tarfile.TarInfo(name)
                    if link:
                        member.type = tarfile.SYMTYPE
                        member.linkname = "outside"
                    archive.addfile(member)
                with self.assertRaises(ValueError):
                    vendor_sources._archive(buffer.getvalue(), "package")


if __name__ == "__main__":
    unittest.main()
