"""Fail closed on missing ScriptNeko source-delivery material, without running the app.

This verifies technical release evidence, not ownership or legal clearance.
The online bootstrap has no bundled application Python runtime to clear here.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import re
import struct
import tomllib
import zlib
from zipfile import ZipFile

from source_snapshot import ROOT, source_files
import vendor_sources
from patcher_companion_release_check import check as check_distant_patcher
from patcher_companion_release_check import ADDITIONAL_PATCHERS

GPL_SHA256 = "3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986"
BANNED_RUNTIME_PACKAGES = {"xlrd", "xlwt", "fmod-toolkit", "pyfmodex", "unitypy"}
REQUIRED = {
    "LICENSE", "LICENSING.md", "THIRD_PARTY.md", "SOURCE.txt", "CONTRIBUTING.md",
    "pyproject.toml", "uv.lock", "requirements.txt", "package.json", "pnpm-lock.yaml",
    "Install.ps1", "Start.ps1", "tools/build_release.py", "tools/release_materials.py",
    "tools/vendor_sources.py", "tools/vendor_assets.cjs",
    "docs/licenses/ASSETS.md", "docs/licenses/assets.json",
    "docs/licenses/BROWSER_SOURCES.md", "tools/vendor/browser-sources/manifest.json",
    "tools/vendor/browser-sources/README.md", "appearance/neko/InterVariable.woff2",
    "appearance/neko/Inter-LICENSE.txt", "docs/en/README.md",
    "docs/en/getting-started/installation.md", "docs/en/operations/distribution.md",
    "docs/en/development/contributing.md",
}
PATCHER_DIRECTORY = "static/runtime/game-patcher/"
MAX_PATCHER_SOURCE = 8 * 1024 * 1024


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _name(requirement: str) -> str:
    match = re.match(r"^\s*([A-Za-z0-9][A-Za-z0-9_.-]*)", requirement)
    if not match:
        raise ValueError("Invalid dependency name in release metadata")
    return re.sub(r"[-_.]+", "-", match.group(1)).lower()


def runtime_dependencies(project: dict, lock: dict) -> set[str]:
    """Conservative all-platform/all-product-extras closure; development groups excluded."""
    metadata = project["project"]
    root_name = _name(metadata["name"])
    declared = {_name(value) for value in metadata.get("dependencies", [])}
    for values in metadata.get("optional-dependencies", {}).values():
        declared.update(_name(value) for value in values)
    records: dict[str, list[dict]] = {}
    for item in lock.get("package", []):
        records.setdefault(_name(item["name"]), []).append(item)
    roots = records.get(root_name, [])
    if len(roots) != 1:
        raise ValueError("Lockfile must contain exactly one application root")
    locked = list(roots[0].get("dependencies", []))
    for values in roots[0].get("optional-dependencies", {}).values():
        locked.extend(values)
    if {_name(value["name"]) for value in locked} != declared:
        raise ValueError("Runtime lock root differs from project dependencies; refresh uv.lock")
    pending = [(value["name"], tuple(value.get("extra", []))) for value in locked]
    visited = set()
    selected = set()
    while pending:
        name, extras = pending.pop()
        name = _name(name)
        key = name, tuple(sorted(extras))
        if key in visited:
            continue
        visited.add(key)
        selected.add(name)
        if name not in records:
            raise ValueError(f"Missing locked runtime dependency: {name}")
        for package in records[name]:
            children = list(package.get("dependencies", []))
            for extra in extras:
                children.extend(package.get("optional-dependencies", {}).get(extra, []))
            pending.extend((value["name"], tuple(value.get("extra", []))) for value in children)
    forbidden = selected & BANNED_RUNTIME_PACKAGES
    if forbidden:
        raise ValueError("Disallowed runtime dependency selection: " + ", ".join(sorted(forbidden)))
    return selected


def _constants(raw: bytes) -> dict:
    """Read literal build declarations without importing code from the release tree."""
    result = {}
    def literal(value):
        # A source closure can share an earlier literal tuple of resource names.
        # Resolve only that data form; never evaluate calls, imports, operators,
        # attributes, comprehensions or a forward/unknown reference.
        if isinstance(value, ast.Tuple) and any(isinstance(item, ast.Starred) for item in value.elts):
            items = []
            for item in value.elts:
                if isinstance(item, ast.Starred):
                    expanded = result.get(item.value.id) if isinstance(item.value, ast.Name) else None
                    if not isinstance(expanded, tuple) or not all(isinstance(name,str) for name in expanded):
                        raise ValueError('Source resource names must be an earlier literal tuple')
                    items.extend(expanded)
                else:
                    items.append(ast.literal_eval(item))
            return tuple(items)
        return ast.literal_eval(value)
    for statement in ast.parse(raw).body:
        if isinstance(statement, ast.Assign):
            for target in statement.targets:
                if isinstance(target, ast.Name):
                    try:
                        result[target.id] = literal(statement.value)
                    except (ValueError, TypeError):
                        pass
    return result


def frozen_resources(executable: bytes, wanted: dict[str, int]) -> dict[str, bytes]:
    """Read only bounded data entries from the documented PyInstaller CArchive.

    This independent reader uses the cookie/TOC field layout documented in
    PyInstaller 6.22.3's public archive reader; no third-party code is imported:
    https://github.com/pyinstaller/pyinstaller/blob/v6.22.3/PyInstaller/archive/readers.py
    It neither loads Python modules nor executes any executable contents.
    """
    cookie_format = "!8sIIII64s"
    cookie_size = struct.calcsize(cookie_format)
    magic = b"MEI\014\013\012\013\016"
    location = executable.rfind(magic)
    if location < 0 or location + cookie_size > len(executable):
        raise ValueError("Patcher executable has no complete frozen archive cookie")
    _, archive_size, toc_offset, toc_size, _, python_library = struct.unpack(
        cookie_format, executable[location:location + cookie_size])
    start = location + cookie_size - archive_size
    if (start < 0 or archive_size < cookie_size or not python_library.strip(b"\0")
            or not 0 < toc_size <= 4 * 1024 * 1024
            or toc_offset + toc_size > archive_size - cookie_size):
        raise ValueError("Patcher frozen archive boundaries are invalid")
    toc = executable[start + toc_offset:start + toc_offset + toc_size]
    position, count, found = 0, 0, {}
    entry_format = "!IIIIBc"
    header_size = struct.calcsize(entry_format)
    while position < len(toc):
        count += 1
        if count > 20_000 or len(toc) - position < header_size:
            raise ValueError("Patcher frozen archive table exceeds its limits")
        record_size, offset, size, expanded, compression, typecode = struct.unpack(
            entry_format, toc[position:position + header_size])
        if record_size <= header_size or position + record_size > len(toc):
            raise ValueError("Patcher frozen archive table entry is invalid")
        name_bytes = toc[position + header_size:position + record_size].rstrip(b"\0")
        if b"\0" in name_bytes:
            raise ValueError("Patcher frozen archive name contains an internal terminator")
        name = name_bytes.decode("utf-8").replace("\\", "/")
        position += record_size
        if name not in wanted:
            continue
        maximum = wanted[name]
        if (name in found or expanded > maximum or offset + size > toc_offset
                or compression not in (0, 1) or typecode not in (b"x", b"b")):
            raise ValueError("Patcher frozen source resource is duplicate, invalid or oversized")
        stored = executable[start + offset:start + offset + size]
        if compression:
            decoder = zlib.decompressobj()
            contents = decoder.decompress(stored, maximum + 1)
            if decoder.unconsumed_tail or decoder.unused_data or not decoder.eof:
                raise ValueError("Patcher frozen resource compression is invalid or oversized")
        else:
            contents = stored
        if len(contents) != expanded or len(contents) > maximum:
            raise ValueError("Patcher frozen resource length is invalid")
        found[name] = contents
    if set(found) != set(wanted):
        raise ValueError("Patcher executable is missing frozen source resources")
    return found


class Materials:
    def __init__(self, root: Path, hashes: dict[str, str]):
        self.root, self.hashes = root, hashes

    def read(self, name: str) -> bytes:
        path = PurePosixPath(name)
        if (path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name
                or name not in self.hashes):
            raise ValueError(f"Required release material is not allowlisted: {name}")
        raw = (self.root / name).read_bytes()
        if digest(raw) != self.hashes[name]:
            raise ValueError(f"Release material changed during verification: {name}")
        return raw

    def json(self, name: str) -> dict:
        return json.loads(self.read(name))


def _patcher(materials: Materials) -> dict:
    receipt = materials.json(PATCHER_DIRECTORY + "runtime.json")
    runtime = _constants(materials.read("src/scriptneko/game_patches/__init__.py"))["RUNTIME_VERSION"]
    declarations = _constants(materials.read("src/scriptneko/game_patches/source_delivery.py"))
    if (receipt.get("schema_version") != 1 or receipt.get("runtime_version") != runtime
            or receipt.get("platform") != "windows-x86_64"
            or receipt.get("executable") != "ScriptNekoPatcher.exe"
            or receipt.get("source_bundle") != "ScriptNekoPatcher-source.zip"):
        raise ValueError("Patcher runtime receipt has unexpected identity")
    raw = materials.read(PATCHER_DIRECTORY + receipt["source_bundle"])
    executable = materials.read(PATCHER_DIRECTORY + receipt["executable"])
    notices = materials.read(PATCHER_DIRECTORY + "THIRD_PARTY_LICENSES.txt")
    for data, size, sha in ((raw, "source_bundle_size", "source_bundle_sha256"),
                            (executable, "size", "sha256"),
                            (notices, "license_size", "license_sha256")):
        if len(data) != receipt[size] or digest(data) != receipt[sha]:
            raise ValueError("Patcher executable/source/notices differ from their build receipt")
    if not 0 < len(raw) <= MAX_PATCHER_SOURCE or len(executable) > 100 * 1024 * 1024:
        raise ValueError("Patcher material exceeds its reviewed limits")
    source_files = declarations.get("SOURCE_FILES")
    if not isinstance(source_files, tuple) or not source_files or not all(isinstance(v, str) for v in source_files):
        raise ValueError("Invalid explicit patcher source closure")
    with ZipFile(BytesIO(raw)) as archive:
        members = archive.infolist()
        if (len(members) != len({entry.filename for entry in members})
                or {entry.filename for entry in members} != set(source_files) | {
                    "SOURCE_MANIFEST.json", "THIRD_PARTY_LICENSES.txt"}
                or sum(entry.file_size for entry in members) > 16 * 1024 * 1024
                or any(entry.file_size > MAX_PATCHER_SOURCE or entry.flag_bits & 1
                       or entry.is_dir() for entry in members)):
            raise ValueError("Patcher source ZIP differs from its explicit closure")
        manifest = json.loads(archive.read("SOURCE_MANIFEST.json"))
        if (manifest.get("format") != 1 or manifest.get("runtime_version") != runtime
                or set(manifest.get("files", {})) != set(source_files) | {"THIRD_PARTY_LICENSES.txt"}):
            raise ValueError("Patcher source manifest has unexpected identity or closure")
        fingerprint = hashlib.sha256()
        for name in sorted(manifest["files"]):
            data = archive.read(name)
            if manifest["files"][name] != {"size": len(data), "sha256": digest(data)}:
                raise ValueError("Patcher source member differs from its manifest")
            if name in source_files:
                if data != materials.read(name):
                    raise ValueError(f"Patcher source is stale relative to application source: {name}")
                fingerprint.update(name.encode() + b"\0" + hashlib.sha256(data).digest() + b"\n")
            elif data != notices:
                raise ValueError("Patcher source notice differs from distributed notice")
    if (manifest.get("source_fingerprint") != fingerprint.hexdigest()
            or receipt.get("source_fingerprint") != fingerprint.hexdigest()):
        raise ValueError("Patcher source fingerprint differs from its exact source")
    resource = "scriptneko-source/" + receipt["source_bundle"]
    frozen = frozen_resources(executable, {resource: MAX_PATCHER_SOURCE,
                                          "scriptneko-source/source.json": 4096})
    if frozen[resource] != raw:
        raise ValueError("Patcher EXE does not embed its exact corresponding source ZIP")
    embedded = json.loads(frozen["scriptneko-source/source.json"])
    if embedded != {"format": 1, "runtime_version": runtime, "size": len(raw), "sha256": digest(raw)}:
        raise ValueError("Patcher embedded source metadata differs from the source ZIP")
    return {"runtime_version": runtime, "executable": PATCHER_DIRECTORY + receipt["executable"],
            "source_archive": PATCHER_DIRECTORY + receipt["source_bundle"],
            "source_sha256": digest(raw), "source_fingerprint": fingerprint.hexdigest(),
            "delivery": "same-archive-and-embedded-in-executable",
            "extraction": "--extract-source OUTPUT.zip"}


def verify(root: Path, hashes: dict[str, str]) -> dict | None:
    root = Path(root)
    materials = Materials(root, hashes)
    project = tomllib.loads(materials.read("pyproject.toml").decode("utf-8"))
    if (_name(project["project"].get("name", "fixture")) != "scriptneko"
            and not any(name.startswith("src/scriptneko/") for name in hashes)):
        # Source_snapshot/build_release also have intentional tiny generic fixtures.
        return None
    missing = REQUIRED - set(hashes)
    if missing:
        raise ValueError("Missing ScriptNeko release material: " + ", ".join(sorted(missing)))
    for name in REQUIRED:
        if not materials.read(name):
            raise ValueError(f"Empty ScriptNeko release material: {name}")
    if digest(materials.read("LICENSE")) != GPL_SHA256 or project["project"].get("license") != "GPL-3.0-only":
        raise ValueError("Project GPL license text/declaration differs from the reviewed terms")
    for module in project.get("tool", {}).get("setuptools", {}).get("py-modules", []):
        materials.read(module + ".py")
    selected = runtime_dependencies(project, tomllib.loads(materials.read("uv.lock").decode()))
    for line in materials.read("requirements.txt").decode().splitlines():
        if line and not line[0].isspace() and not line.startswith("#") and _name(line) in BANNED_RUNTIME_PACKAGES:
            raise ValueError("Disallowed dependency in production requirements export")
    for name in hashes:
        path = PurePosixPath(name)
        if re.fullmatch(r"(?:lib)?fmod(?:64|studio)?\.(?:dll|so|dylib)", path.name, re.I):
            raise ValueError("FMOD native library must not be bundled in this release")
        if path.suffix == ".py" and (name.startswith(("src/", "plugins/")) or len(path.parts) == 1):
            for node in ast.walk(ast.parse(materials.read(name))):
                imports = ([item.name for item in node.names] if isinstance(node, ast.Import)
                           else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
                if any(value.split(".")[0].replace("_", "-").lower() in BANNED_RUNTIME_PACKAGES
                       for value in imports if value):
                    raise ValueError(f"Disallowed runtime import in release source: {name}")
    assets = materials.json("docs/licenses/assets.json")
    if (assets.get("schema_version") != 1 or assets.get("license") != "GPL-3.0-only"
            or assets.get("evidence_kind") != "project-owner-statement" or not assets.get("recorded_date")
            or not assets.get("statement") or not assets.get("assets")):
        raise ValueError("Asset provenance evidence is missing or malformed")
    asset_paths = set()
    for item in assets["assets"]:
        raw = materials.read(item["path"])
        if item["path"] in asset_paths or len(raw) != item["bytes"] or digest(raw) != item["sha256"]:
            raise ValueError("Asset changed without an updated provenance record")
        asset_paths.add(item["path"])
        if item.get("copy_of") and raw != materials.read(item["copy_of"]):
            raise ValueError("Recorded asset copy differs from its source")
    actual_assets = {
        name for name in hashes
        if PurePosixPath(name).suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico"}
        and name.startswith(("appearance/", "examples/themes/", "tools/launcher_assets/"))
    }
    if actual_assets != asset_paths:
        raise ValueError("Theme/launcher asset set differs from the reviewed provenance register")
    browser_manifest = materials.json("tools/vendor/browser-sources/manifest.json")
    if (len(browser_manifest.get("components", [])) != len(vendor_sources.COMPONENT_NAMES)
            or {item.get("name") for item in browser_manifest["components"]}
            != vendor_sources.COMPONENT_NAMES):
        raise ValueError("Release source manifest must cover all three browser libraries")
    for component in browser_manifest["components"]:
        for kind in ("source", "distribution"):
            materials.read("tools/vendor/browser-sources/" + component[kind]["file"])
        for kind in ("bundle", "notice"):
            materials.read(component[kind]["destination"])
    browser = vendor_sources.verify(root)
    patcher = _patcher(materials)
    def read_bounded(name, maximum):
        data = materials.read(name)
        if len(data) > maximum:
            raise ValueError("Optional installer release material exceeded its bound")
        return data
    companion = check_distant_patcher(hashes, read_bounded)
    optional = {} if companion is None else {"stock_copy_patcher": companion}
    for key, verify, _, _, _ in ADDITIONAL_PATCHERS:
        candidate = verify(hashes, read_bounded)
        if candidate is not None:
            optional[key] = candidate
    return {"application": {"delivery": "same-package-source", "instructions": "SOURCE.txt",
                             "version": project["project"]["version"]},
            "browser_libraries": browser, "patcher": patcher,
            "asset_provenance_record": "docs/licenses/assets.json",
            "runtime_dependency_selection": {"mode": "locked-production-all-extras",
                                              "packages": sorted(selected)},
            "verification_scope": "technical-material-and-integrity-checks; not legal clearance",
            "offline_application_runtime": "not-bundled-online-source-bootstrap", **optional}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    hashes = {path.relative_to(args.root).as_posix(): digest(path.read_bytes())
              for path in source_files(args.root)}
    print(json.dumps(verify(args.root, hashes), indent=2))


if __name__ == "__main__":
    main()
