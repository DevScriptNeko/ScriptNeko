"""Verify the compact package without importing application code or launching tools.

The outer manifest identifies the runnable files below system/app. New packages
include the complete editable source in a verified archive alongside app.py.
Hashes detect changed bytes; they are not a publisher signature or trust policy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tomllib

APPLICATION_ROOT = "system/app"
APPLICATION_MANIFEST = APPLICATION_ROOT + "/RELEASE.json"
OUTER_FILES = {"Start.ps1", "Install.ps1", "Start.sh", "README.txt", "SOURCE.txt", "LICENSE"}
TEMPLATES = {name: "tools/distribution/" + name for name in OUTER_FILES - {"LICENSE"}}
DISTRIBUTION = "online-source-bootstrap"
MAX_MANIFEST_BYTES = 16 * 1024 * 1024


def safe_name(name):
    """Require one unambiguous portable relative file name, without normalizing it."""
    if not isinstance(name, str) or not name or name == "." or "\\" in name or ":" in name:
        raise ValueError("Unsafe distribution path")
    path = PurePosixPath(name)
    reserved = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                *(f"lpt{i}" for i in range(1, 10))}
    if path.is_absolute() or path.as_posix() != name or any(
        part in {".", ".."} or part.endswith((" ", "."))
        or part.split(".")[0].casefold() in reserved
        or any(ord(c) < 32 or c in '<>"|?*' for c in part) for part in path.parts
    ):
        raise ValueError("Unsafe distribution path")
    return path


def validate_names(names):
    files = set()
    directories = set()
    prefixes = {}
    for name in names:
        path = safe_name(name)
        folded = name.casefold()
        if folded in files:
            raise ValueError("Distribution file names collide on Windows")
        if folded in directories:
            raise ValueError("Distribution file is also a parent directory")
        for index in range(1, len(path.parts) + 1):
            prefix = "/".join(path.parts[:index])
            key = prefix.casefold()
            if key in prefixes and prefixes[key] != prefix:
                raise ValueError("Distribution path components differ only in case")
            prefixes[key] = prefix
            if index < len(path.parts):
                if key in files:
                    raise ValueError("Distribution parent directory is also a file")
                directories.add(key)
        files.add(folded)


def _json(raw):
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("Distribution manifest too large")

    def unique(items):
        value = {}
        for key, item in items:
            if key in value:
                raise ValueError("Duplicate distribution manifest key")
            value[key] = item
        return value

    value = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(value, dict):
        raise ValueError("Invalid distribution manifest")
    return value


def _file(root, name):
    path = root.joinpath(*safe_name(name).parts)
    if not path.resolve().is_relative_to(root):
        raise ValueError("Distribution file escapes package")
    relative = path.relative_to(root)
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink() or current.is_junction():
            raise ValueError("Distribution entries must not be links")
    if not path.is_file():
        raise ValueError("Missing distribution file: " + name)
    return path


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _files(manifest):
    files = manifest.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("Invalid distribution file manifest")
    validate_names(files)
    if any(not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest)
           for digest in files.values()):
        raise ValueError("Invalid distribution checksum")
    return files


def verify_package(root, *, require_pristine=False):
    """Verify both layers; optional pristine check rejects unlisted extraction files.

    After installation, environments and caches are intentionally not included in
    the source manifest. Use require_pristine only before installing/starting.
    """
    root = Path(root).resolve()
    raw = _file(root, "RELEASE.json").read_bytes()
    outer = _json(raw)
    if (type(outer.get("format")) is not int or outer.get("format") not in {2, 3} or outer.get("layout") != "compact"
            or outer.get("distribution") != DISTRIBUTION
            or outer.get("application_root") != APPLICATION_ROOT
            or outer.get("application_manifest") != APPLICATION_MANIFEST
            or not isinstance(outer.get("version"), str) or not outer["version"]):
        raise ValueError("Invalid compact distribution manifest")
    files = _files(outer)
    if not OUTER_FILES <= files.keys() or APPLICATION_MANIFEST not in files:
        raise ValueError("Incomplete compact distribution")
    if any(name not in OUTER_FILES and not name.startswith(APPLICATION_ROOT + "/") for name in files):
        raise ValueError("Unexpected compact distribution entry")
    for name, digest in files.items():
        if _hash(_file(root, name)) != digest:
            raise ValueError("Distribution contents changed: " + name)
    if require_pristine:
        actual = set()
        for path in root.rglob("*"):
            if path.is_symlink() or path.is_junction():
                raise ValueError("Distribution entries must not be links")
            if path.is_file():
                actual.add(path.relative_to(root).as_posix())
        if actual != set(files) | {"RELEASE.json"}:
            raise ValueError("Unlisted files in pristine distribution")
    inner = _json(_file(root, APPLICATION_MANIFEST).read_bytes())
    modern = outer['format'] == 3
    if (type(inner.get("format")) is not int or inner.get("format") != (2 if modern else 1) or inner.get("distribution") != DISTRIBUTION
            or inner.get("version") != outer["version"]):
        raise ValueError("Application release differs from compact distribution")
    inner_files = _files(inner)
    if not {"app.py", "pyproject.toml", "uv.lock", "Install.ps1", "Start.ps1", "Start.sh"} <= inner_files.keys():
        raise ValueError("Incomplete shared application source")
    mapped = {APPLICATION_ROOT + "/" + name: digest for name, digest in inner_files.items()}
    actual_mapped = {name: digest for name, digest in files.items()
                     if name.startswith(APPLICATION_ROOT + "/") and name != APPLICATION_MANIFEST}
    if mapped != actual_mapped:
        raise ValueError("Outer and application manifests disagree")
    if outer.get("application_manifest_sha256") != files[APPLICATION_MANIFEST]:
        raise ValueError("Application manifest checksum differs")
    project = tomllib.loads(_file(root, APPLICATION_ROOT + "/pyproject.toml").read_text(encoding="utf-8"))
    if project.get("project", {}).get("version") != outer["version"]:
        raise ValueError("Product versions differ")
    if files["LICENSE"] != inner_files.get("LICENSE"):
        raise ValueError("Root license differs from shared source")
    preferred_files = inner_files
    if modern:
        from source_archive import ARCHIVE_NAME, SourceArchive, require_additional_patcher_projections, require_patcher_projection
        from user_distribution import projection, projection_manifest

        if ('source_material' not in outer or 'source_material' not in inner
                or outer.get('source_delivery') != inner.get('source_delivery')
                or outer.get('source_material') != inner.get('source_material')
                or ARCHIVE_NAME not in inner_files):
            raise ValueError('Source archive metadata differs between manifests')
        with SourceArchive(_file(root, APPLICATION_ROOT + '/' + ARCHIVE_NAME), inner.get('source_delivery')) as source:
            selected = projection(None, source.files)
            companion = require_patcher_projection(source.files, selected, source.read)
            if companion != (inner['source_material'] or {}).get('stock_copy_patcher'):
                raise ValueError('Optional Distant installer source material differs from the archived source')
            optional = require_additional_patcher_projections(source.files, selected, source.read)
            if any(value != (inner['source_material'] or {}).get(key) for key, value in optional.items()):
                raise ValueError('Optional installer source material differs from the archived source')
            expected = {name: source.files[original] for name, original in selected.items()}
            expected['source-manifest.json'] = hashlib.sha256(projection_manifest(selected)).hexdigest()
            expected[ARCHIVE_NAME] = inner_files[ARCHIVE_NAME]
            if inner_files != expected:
                raise ValueError('Installed application differs from its exact source projection')
            preferred_files = dict(source.files)
    elif (any(name.casefold() == 'scriptneko-source.zip' for name in inner_files)
          or any(isinstance(value, dict) and value.get('delivery') == 'same-package-source-archive'
                 for value in (outer.get('source_delivery'), inner.get('source_delivery')))):
        raise ValueError('Source archive metadata requires the new distribution format')
    for name, source in TEMPLATES.items():
        if files[name] != preferred_files.get(source):
            raise ValueError("Root launcher/instructions differ from their source template")
    return {"version": outer["version"], "distribution": DISTRIBUTION, "layout": "compact",
            "application_root": APPLICATION_ROOT, "files": len(files),
            "application_files": len(inner_files),
            "source_files": len(preferred_files),
            "manifest_sha256": hashlib.sha256(raw).hexdigest(), "pristine": require_pristine}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--pristine", action="store_true")
    args = parser.parse_args()
    print(json.dumps(verify_package(args.root, require_pristine=args.pristine), indent=2))
