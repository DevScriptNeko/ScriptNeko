"""Check the public asset view of the generated manual against candidate hashes."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


CONTROL_FILES = {"build.json", ".assetsignore"}
ASSETSIGNORE = b"build.json\n.assetsignore\n"


def public_hashes(directory: Path) -> dict[str, str]:
    if not directory.is_dir():
        raise ValueError(f"Missing generated directory: {directory}")
    if (directory / ".assetsignore").read_bytes() != ASSETSIGNORE:
        raise ValueError("Generated .assetsignore does not exclude both control files")
    if not (directory / "build.json").is_file():
        raise ValueError("Generated site has no private build receipt")
    result = {}
    for path in directory.rglob("*"):
        if not path.is_file():
            continue
        name = path.relative_to(directory).as_posix()
        if name in CONTROL_FILES:
            continue
        if path.suffix.lower() in {".zip", ".exe"}:
            raise ValueError(f"Executable or archive in public asset view: {name}")
        result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fresh", type=Path)
    parser.add_argument("committed", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    reference = json.loads(args.reference.read_text(encoding="utf-8"))
    required = {
        "index.html", "features/screen-ocr.html", "features/game-detection.html",
        "features/luna-and-overlay.html", "features/export-and-patch.html",
        "examples/moon-archive.ocr.json", "assets/screens/luna-tooltip.png",
    }
    if (reference.get("schema_version") != 1 or len(reference.get("files", {})) != 259
            or not required.issubset(reference["files"])):
        raise ValueError("Unexpected candidate site reference manifest")
    expected = reference["files"]
    for label, directory in (("fresh", args.fresh), ("committed", args.committed)):
        actual = public_hashes(directory)
        if actual != expected:
            missing = sorted(expected.keys() - actual.keys())
            extra = sorted(actual.keys() - expected.keys())
            changed = sorted(name for name in expected.keys() & actual.keys() if expected[name] != actual[name])
            print(f"{label}: {len(missing)} missing, {len(extra)} extra, {len(changed)} changed")
            for name in (missing + extra + changed)[:20]:
                print(name)
            return 1
    print(f"Verified {len(expected)} expected deployable public files byte-for-byte in fresh and committed builds")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
