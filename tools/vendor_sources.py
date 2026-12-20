"""Verify pinned browser preferred sources offline; explicitly fetch only on request.

This release/build helper never extracts archives or executes upstream code.
Normal application startup does not call it and never downloads dependencies.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import tarfile
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DIRECTORY = Path("tools/vendor/browser-sources")
MAX_ARCHIVE_BYTES = 32 * 1024 * 1024
MAX_UNPACKED_BYTES = 256 * 1024 * 1024
MAX_MEMBERS = 10_000
COMPONENT_NAMES = {"socket.io-client", "papaparse", "js-sha256"}


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _archive(data: bytes, prefix: str) -> dict[str, bytes]:
    """Read regular files in memory without honoring tar links or extracting paths."""
    if len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError("Source archive exceeds its size limit")
    result: dict[str, bytes] = {}
    seen: set[str] = set()
    unpacked = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for index, member in enumerate(archive):
            if index >= MAX_MEMBERS:
                raise ValueError("Too many archive members")
            path = PurePosixPath(member.name)
            if (path.is_absolute() or ".." in path.parts or "\\" in member.name
                    or ":" in member.name or not path.parts or path.parts[0] != prefix):
                raise ValueError("Unsafe source archive path")
            if member.name in seen:
                raise ValueError("Duplicate source archive member")
            seen.add(member.name)
            if member.isdir():
                continue
            if not member.isfile():
                raise ValueError("Links and special source archive entries are unsupported")
            unpacked += member.size
            if member.size < 0 or unpacked > MAX_UNPACKED_BYTES:
                raise ValueError("Source archive expands beyond its size limit")
            source = archive.extractfile(member)
            if source is None:
                raise ValueError("Missing source archive file contents")
            result["/".join(path.parts[1:])] = source.read()
    return result


def _relative(root: Path, name: str) -> Path:
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or "\\" in name or ":" in name:
        raise ValueError("Unsafe manifest path")
    resolved = root / name
    if not resolved.resolve().is_relative_to(root.resolve()):
        raise ValueError("Manifest path escapes root")
    return resolved


def _download(record: dict, destination: Path) -> None:
    upstream = record.get("curation", {}).get("upstream", record)
    url = upstream["url"]
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname not in {
        "codeload.github.com", "registry.npmjs.org"
    } or parsed.username or parsed.password:
        raise ValueError("Source URL must use an approved primary HTTPS host")
    request = Request(url, headers={"User-Agent": "ScriptNeko-source-verifier/1"})
    with urlopen(request, timeout=60) as response:
        final = urlsplit(response.url)
        if final.scheme != "https" or final.hostname != parsed.hostname:
            raise ValueError("Source download redirected outside its pinned origin")
        data = response.read(MAX_ARCHIVE_BYTES + 1)
    if len(data) != upstream["bytes"] or _digest(data) != upstream["sha256"]:
        raise ValueError("Downloaded source differs from the pinned upstream archive")
    if "curation" in record:
        data = _curate_source(data, record)
    if len(data) != record["bytes"] or _digest(data) != record["sha256"]:
        raise ValueError("Curated source differs from the pinned local archive")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".download")
    try:
        temporary.write_bytes(data)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def _curate_source(data: bytes, record: dict) -> bytes:
    """Remove only listed optional upstream media and examples/tests."""
    curation = record["curation"]
    if curation.get("kind") != "exclude-optional-media" or len(data) > MAX_ARCHIVE_BYTES:
        raise ValueError("Unsupported source curation")
    prefix = record["prefix"]
    _archive(data, prefix)
    excluded = set(curation["excluded_files"])
    if len(excluded) != len(curation["excluded_files"]):
        raise ValueError("Duplicate excluded source path")
    seen: set[str] = set()
    tar_bytes = io.BytesIO()
    with tarfile.open(fileobj=tar_bytes, mode="w:") as target:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as source:
            for member in source:
                path = "/".join(PurePosixPath(member.name).parts[1:])
                if path in excluded:
                    if not member.isfile():
                        raise ValueError("Excluded source path is not a regular file")
                    seen.add(path)
                    continue
                target.addfile(member, source.extractfile(member) if member.isfile() else None)
    if seen != excluded:
        raise ValueError("Pinned excluded inventory differs from upstream")
    result = gzip.compress(tar_bytes.getvalue(), compresslevel=9, mtime=0)
    _archive(result, prefix)
    return result


def verify(root: Path = ROOT, *, fetch_missing: bool = False) -> list[dict]:
    directory = root / DIRECTORY
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise ValueError("Unsupported browser source manifest")
    if (len(manifest.get("components", [])) != len(COMPONENT_NAMES)
            or {item.get("name") for item in manifest["components"]} != COMPONENT_NAMES):
        raise ValueError("Browser source manifest must cover all three shipped libraries")
    packages = json.loads((root / "package.json").read_text(encoding="utf-8"))
    results = []
    for component in manifest["components"]:
        name, version = component["name"], component["version"]
        if packages["devDependencies"].get(name) != version:
            raise ValueError(f"Browser source version is stale: {name}")
        archives = {}
        for kind in ("source", "distribution"):
            record = component[kind]
            if Path(record["file"]).name != record["file"]:
                raise ValueError("Archive filename must be a basename")
            path = _relative(directory, record["file"])
            if not path.exists() and fetch_missing:
                _download(record, path)
            data = path.read_bytes()
            if len(data) != record["bytes"] or _digest(data) != record["sha256"]:
                raise ValueError(f"Pinned archive integrity failed: {record['file']}")
            if kind == "distribution":
                integrity = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
                if integrity != record["integrity"]:
                    raise ValueError(f"NPM integrity failed: {name}")
            prefix = record["prefix"] if kind == "source" else "package"
            archives[kind] = _archive(data, prefix)
        source, distribution = archives["source"], archives["distribution"]
        for required in component["source"]["required_files"]:
            if _digest(source[required["path"]]) != required["sha256"]:
                raise ValueError(f"Preferred source or build material differs: {name}")
        shipped_records = [(kind, component[kind]) for kind in ("bundle", "notice")]
        shipped_records.extend(("bundle", record) for record in component.get("additional_bundles", []))
        for kind, record in shipped_records:
            shipped = _relative(root, record["destination"]).read_bytes()
            if (_digest(shipped) != record["sha256"]
                    or shipped != distribution[record["package_path"]]):
                raise ValueError(f"Shipped {kind} differs from pinned NPM package: {name}")
        for files, prefix in ((source, component["source_package_subdir"]),
                              (distribution, "")):
            package = json.loads(files[prefix + "package.json"])
            if package["name"] != name or package["version"] != version:
                raise ValueError(f"Source/distribution identity differs: {name}")
        results.append({"name": name, "version": version,
                        "source_sha256": component["source"]["sha256"],
                        "distribution_sha256": component["distribution"]["sha256"],
                        "preferred_source_files": len(source)})
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch-missing", action="store_true",
                        help="Explicitly download missing archives from pinned primary URLs")
    args = parser.parse_args()
    for result in verify(fetch_missing=args.fetch_missing):
        print(f"Verified {result['name']} {result['version']}: preferred source, build material, bundle, notice")


if __name__ == "__main__":
    main()
