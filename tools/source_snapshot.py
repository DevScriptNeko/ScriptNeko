"""Build and verify an allowlisted SOURCE checkpoint, never a production backup.

Restore only into a new directory. This tool does not package user data or secrets.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_PARTS = {"__pycache__", "node_modules", ".git", "backups", "projects", "translator",
                  ".mobile-test", ".artifacts", ".runtime", ".tooling", ".venv"}
EXCLUDED_NAMES = {"config.json", "projects.json", ".env"}
DISTANT_PATCHER_DIRECTORY = "static/runtime/game-patcher/stock-copy-v18/"
DISTANT_PATCHER_BINDING = "src/scriptneko/game_patches/distant_runtime_binding.json"
DISTANT_PATCHER_RESOURCES = frozenset(DISTANT_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
CLOCKWORK_PATCHER_DIRECTORY = "static/runtime/game-patcher/clockwork-stock-copy-v19/"
CLOCKWORK_PATCHER_BINDING = "src/scriptneko/game_patches/clockwork_runtime_binding.json"
CLOCKWORK_PATCHER_RESOURCES = frozenset(CLOCKWORK_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
BUSTAFELLOWS_PATCHER_DIRECTORY = "static/runtime/game-patcher/bustafellows-stock-copy-v110/"
BUSTAFELLOWS_PATCHER_BINDING = "src/scriptneko/game_patches/bustafellows_runtime_binding.json"
BUSTAFELLOWS_PATCHER_RESOURCES = frozenset(BUSTAFELLOWS_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
SHORT_RESIZE_PATCHER_DIRECTORY = "static/runtime/game-patcher/short-resize-v111/"
SHORT_RESIZE_PATCHER_BINDING = "src/scriptneko/game_patches/short_resize_runtime_binding.json"
SHORT_RESIZE_PATCHER_RESOURCES = frozenset(SHORT_RESIZE_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
MIDBLOCK_PATCHER_DIRECTORY = "static/runtime/game-patcher/midblock-growth-v112/"
MIDBLOCK_PATCHER_BINDING = "src/scriptneko/game_patches/norco_midblock_runtime_binding.json"
MIDBLOCK_PATCHER_RESOURCES = frozenset(MIDBLOCK_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
MIDBLOCK_SHRINK_PATCHER_DIRECTORY = "static/runtime/game-patcher/midblock-shrink-v113/"
MIDBLOCK_SHRINK_PATCHER_BINDING = "src/scriptneko/game_patches/nightshade_shrink_runtime_binding.json"
MIDBLOCK_SHRINK_PATCHER_RESOURCES = frozenset(MIDBLOCK_SHRINK_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
OXENFREE_REFLECTION_PATCHER_DIRECTORY = "static/runtime/game-patcher/oxenfree-reflections-v123/"
OXENFREE_REFLECTION_PATCHER_BINDING = "src/scriptneko/game_patches/oxenfree_reflection_runtime_binding.json"
OXENFREE_REFLECTION_PATCHER_RESOURCES = frozenset(OXENFREE_REFLECTION_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
OXENFREE_MAP_PATCHER_DIRECTORY = "static/runtime/game-patcher/oxenfree-map-stock-v120/"
OXENFREE_MAP_PATCHER_BINDING = "src/scriptneko/game_patches/oxenfree_map_runtime_binding.json"
OXENFREE_MAP_PATCHER_RESOURCES = frozenset(OXENFREE_MAP_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
ELIZA_SHRINK_DIRECTORY = "static/runtime/game-patcher/eliza-tex-growth-shrink-v122/"
ELIZA_SHRINK_BINDING = "src/scriptneko/game_patches/eliza_large_shrink_runtime_binding.json"
ELIZA_SHRINK_RESOURCES = frozenset(ELIZA_SHRINK_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
CHRONO_PATCHER_DIRECTORY = "static/runtime/game-patcher/chrono-stock-copy-v110/"
CHRONO_PATCHER_BINDING = "src/scriptneko/game_patches/chrono_runtime_binding.json"
CHRONO_PATCHER_RESOURCES = frozenset(CHRONO_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
LMRR_PATCHER_DIRECTORY = "static/runtime/game-patcher/lmrr-english-two-csv-v114/"
LMRR_PATCHER_BINDING = "src/scriptneko/game_patches/lmrr_english_csv_runtime_binding.json"
LMRR_PATCHER_RESOURCES = frozenset(LMRR_PATCHER_DIRECTORY + name for name in
    ("runtime.json", "ScriptNekoPatcher.exe", "ScriptNekoPatcher-source.zip", "THIRD_PARTY_LICENSES.txt"))
OPTIONAL_PATCHERS = (
    (CHRONO_PATCHER_DIRECTORY, CHRONO_PATCHER_BINDING, CHRONO_PATCHER_RESOURCES),
    (LMRR_PATCHER_DIRECTORY, LMRR_PATCHER_BINDING, LMRR_PATCHER_RESOURCES),
    (OXENFREE_REFLECTION_PATCHER_DIRECTORY, OXENFREE_REFLECTION_PATCHER_BINDING, OXENFREE_REFLECTION_PATCHER_RESOURCES),
    (ELIZA_SHRINK_DIRECTORY, ELIZA_SHRINK_BINDING, ELIZA_SHRINK_RESOURCES),
    (OXENFREE_MAP_PATCHER_DIRECTORY, OXENFREE_MAP_PATCHER_BINDING, OXENFREE_MAP_PATCHER_RESOURCES),
    (MIDBLOCK_SHRINK_PATCHER_DIRECTORY, MIDBLOCK_SHRINK_PATCHER_BINDING, MIDBLOCK_SHRINK_PATCHER_RESOURCES),
    (MIDBLOCK_PATCHER_DIRECTORY, MIDBLOCK_PATCHER_BINDING, MIDBLOCK_PATCHER_RESOURCES),
    (DISTANT_PATCHER_DIRECTORY, DISTANT_PATCHER_BINDING, DISTANT_PATCHER_RESOURCES),
    (CLOCKWORK_PATCHER_DIRECTORY, CLOCKWORK_PATCHER_BINDING, CLOCKWORK_PATCHER_RESOURCES),
    (BUSTAFELLOWS_PATCHER_DIRECTORY, BUSTAFELLOWS_PATCHER_BINDING, BUSTAFELLOWS_PATCHER_RESOURCES),
    (SHORT_RESIZE_PATCHER_DIRECTORY, SHORT_RESIZE_PATCHER_BINDING, SHORT_RESIZE_PATCHER_RESOURCES),
)


def optional_patcher_file(name):
    folded = name.casefold()
    return any(name == binding or folded.startswith(directory)
               for directory, binding, _ in OPTIONAL_PATCHERS)


def source_files(root: Path = ROOT, *, include_distant_patcher: bool = False,
                 optional_bindings: set[str] | None = None) -> list[Path]:
    # Resolve the expected location for this inventory. Each file still resolves
    # independently, including every optional installer resource.
    resolved_root = root.resolve()
    manifest = json.loads((root / "source-manifest.json").read_text(encoding="utf-8"))
    result = set()
    for name in manifest["files"]:
        if optional_patcher_file(name):
            continue
        path = root / name
        if not path.is_file():
            raise ValueError(f"Missing manifest file: {name}")
        result.add(path)
    for directory, suffixes in manifest["trees"].items():
        for path in (root / directory).rglob("*"):
            if path.suffix not in suffixes or not path.is_file():
                continue
            relative = path.relative_to(root)
            if optional_patcher_file(relative.as_posix()):
                continue
            if set(relative.parts) & EXCLUDED_PARTS or path.name in EXCLUDED_NAMES:
                continue
            if path.name.startswith(".env.") or (path.suffix == ".txt" and path.name != "requirements.txt"):
                continue
            result.add(path)
    if optional_bindings is None:
        optional_bindings = {binding for _, binding, resources in OPTIONAL_PATCHERS if include_distant_patcher
                             and (binding == DISTANT_PATCHER_BINDING
                                  or any((root / name).exists() for name in resources | {binding}))}
    for _, binding, resources in OPTIONAL_PATCHERS:
        if binding not in optional_bindings:
            continue
        for name in resources | {binding}:
            path = root / name
            if not path.is_file() or path.resolve() != resolved_root / name:
                raise ValueError(f"Missing or linked optional installer file: {name}")
            result.add(path)
    for path in result:
        relative = path.relative_to(root)
        if set(relative.parts) & EXCLUDED_PARTS or path.name in EXCLUDED_NAMES:
            raise ValueError(f"Private/runtime entry in manifest: {relative}")
        if path.is_symlink() or not path.resolve().is_relative_to(resolved_root):
            raise ValueError(f"Source entry escapes root: {path.name}")
    if root.resolve() != resolved_root:
        raise ValueError("Source root changed during inventory")
    return sorted(result, key=lambda path: path.relative_to(root).as_posix())


def installed_source_files(root: Path = ROOT) -> list[Path]:
    manifest = json.loads((root / "source-manifest.json").read_text(encoding="utf-8"))
    explicit = set(manifest["files"])
    installed = manifest.get("trees") == {} and "ScriptNeko-source.zip" in explicit
    options = set()
    for _, binding, resources in OPTIONAL_PATCHERS:
        required = resources | {binding}
        included = explicit & required
        if installed and included and included != required:
            raise ValueError("Installed manifest has incomplete optional installer files")
        if installed and included:
            options.add(binding)
    return source_files(root, optional_bindings=options)


def create(destination: Path, root: Path = ROOT) -> int:
    files = installed_source_files(root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    hashes = {}
    with zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            name = path.relative_to(root).as_posix()
            data = path.read_bytes()
            hashes[name] = hashlib.sha256(data).hexdigest()
            archive.writestr(name, data)
        archive.writestr("SNAPSHOT_HASHES.json", json.dumps(hashes, indent=2))
    print(f"Created source checkpoint: {len(files)} files")
    return len(files)


def restore(archive_path: Path, destination: Path) -> int:
    if destination.exists():
        raise ValueError("Restore destination must not exist")
    with zipfile.ZipFile(archive_path) as archive:
        hashes = json.loads(archive.read("SNAPSHOT_HASHES.json"))
        names = archive.namelist()
        if len(names) != len(set(names)) or set(names) != set(hashes) | {"SNAPSHOT_HASHES.json"}:
            raise ValueError("Archive entries differ from snapshot manifest")
        for name, digest in hashes.items():
            path = PurePosixPath(name)
            if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
                raise ValueError("Unsafe archive path")
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise ValueError(f"Snapshot integrity check failed: {name}")
        destination.mkdir(parents=True)
        for name in hashes:
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.read(name))
    print(f"Verified and restored {len(hashes)} source files")
    return len(hashes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    build = commands.add_parser("create")
    build.add_argument("archive", type=Path)
    unpack = commands.add_parser("restore")
    unpack.add_argument("archive", type=Path)
    unpack.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command == "list":
        for path in installed_source_files():
            print(path.relative_to(ROOT).as_posix())
    elif args.command == "create":
        create(args.archive)
    else:
        restore(args.archive, args.destination)


if __name__ == "__main__":
    main()
