# SPDX-License-Identifier: GPL-3.0-only
"""File layout shared by local discovery and offline packaging.

IDs remain independent of directory layout. Bundled code may live in a
category, data packages in games/<game>/<part>, and installed ZIPs stay flat.
"""
from pathlib import Path
import re

PLUGIN_CATEGORIES = ('ai', 'engines', 'integrations', 'resources', 'tools')
_GAME = re.compile(r"(?:steam-[1-9][0-9]*|vndb-v[1-9][0-9]*|shared|local)-[a-z0-9]+(?:-[a-z0-9]+)*")
_PART = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_ID = re.compile(r"[a-z][a-z0-9_-]{0,63}")


def _linked(path):
    return path.is_symlink() or path.is_junction()


def category_directories(root: Path):
    """Only bundled, fixed categories. Never descend into another package."""
    for category in PLUGIN_CATEGORIES:
        directory = root / category
        if directory.is_dir() and not _linked(directory) and not (directory / 'plugin.json').exists():
            yield directory


def iter_plugin_manifests(root: Path, *, grouped=True):
    """Use a fixed depth so examples, backups and nested code are not loaded."""
    root = Path(root)
    packages = list(root.glob("*/plugin.json"))
    if grouped:
        for directory in category_directories(root):
            packages.extend(path for path in directory.glob("*/plugin.json") if not _linked(path.parent))
    # Preserve the registry order regardless of the category a plugin lives in.
    yield from sorted(packages, key=lambda path: path.parent.name)
    games = root / "games"
    if not grouped or not games.is_dir() or _linked(games) or (games / "plugin.json").exists():
        return
    for game in sorted(games.iterdir()):
        if not game.is_dir() or _linked(game):
            continue
        for part in sorted(game.iterdir()):
            if part.is_dir() and not _linked(part) and (part / "plugin.json").is_file():
                yield part / "plugin.json"


def check_group_manifest(path: Path):
    info = path.lstat()
    if _linked(path) or not path.is_file() or info.st_nlink != 1 or info.st_size > 1024**2:
        raise ValueError("Unsafe grouped plugin manifest")


def check_plugin_location(root: Path, directory: Path, manifest: dict):
    """Check flat IDs, executable categories and data-only game groups."""
    parts = directory.relative_to(root).parts
    pid = manifest["id"]
    if len(parts) == 1 and parts[0] == pid:
        return
    if len(parts) == 2:
        if (parts[0] not in PLUGIN_CATEGORIES or parts[1] != pid or "game_profiles_file" in manifest
                or (directory.parent / "plugin.json").exists()
                or any(_linked(p) for p in (directory.parent, directory, directory / "plugin.json"))):
            raise ValueError("Mismatched plugin ID or invalid plugin category")
        return
    if (len(parts) != 3 or parts[0] != "games" or not _GAME.fullmatch(parts[1])
            or not _PART.fullmatch(parts[2]) or not pid.startswith("profile_")
            or "game_profiles_file" not in manifest or manifest.get("capabilities") != ["game_profiles"]
            or any(_linked(p) for p in (directory.parent.parent, directory.parent, directory, directory / "plugin.json"))):
        raise ValueError("Mismatched plugin ID or invalid game profile location")


def _package_id(root: Path, path: Path) -> str:
    from plugin_manifest import read_manifest, validate_manifest

    if path.parent.parent == root:
        return path.parent.name
    check_group_manifest(path)
    manifest = read_manifest(path)
    validate_manifest(manifest)
    check_plugin_location(root, path.parent, manifest)
    return manifest["id"]


def plugin_directories(root: Path) -> dict[str, Path]:
    """Resolve package IDs for tools without executing any plugin code."""
    root = Path(root)
    result = {}
    for path in iter_plugin_manifests(root):
        directory = path.parent
        pid = _package_id(root, path)
        if pid in result:
            raise ValueError("Duplicate plugin ID")
        result[pid] = directory
    return result


def plugin_directory(root: Path, plugin_id: str) -> Path:
    """Find one source package by ID, including an independently installed ZIP."""
    if not _ID.fullmatch(plugin_id):
        raise ValueError("Invalid plugin ID")
    root = Path(root)
    # Only game bundles can have a directory name different from their ID.
    if not plugin_id.startswith('profile_'):
        found = None
        for parent in (root, *category_directories(root)):
            directory = parent / plugin_id
            path = directory / 'plugin.json'
            if path.is_file() and _package_id(root, path) == plugin_id:
                if found is not None:
                    raise ValueError("Duplicate plugin ID")
                found = directory
        if found is None:
            raise ValueError("Plugin directory not found")
        return found
    try:
        return plugin_directories(root)[plugin_id]
    except KeyError:
        raise ValueError("Plugin directory not found") from None
