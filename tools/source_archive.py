"""Deterministic full preferred source inside the one installed product.

Verification reads bounded ZIP members without extracting or importing them.
SPDX-License-Identifier: GPL-3.0-only
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import stat
import zipfile

from distribution_layout import validate_names

ARCHIVE_NAME = 'ScriptNeko-source.zip'
MANIFEST_NAME = 'SNAPSHOT_HASHES.json'
MAX_MEMBERS = 100000
MAX_MEMBER_BYTES = 256 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024
MAX_MANIFEST_BYTES = 32 * 1024 * 1024
MAX_PATCHER_DECLARATION_BYTES = 1024 * 1024
DELIVERY_FIELDS = {'delivery', 'archive', 'manifest', 'manifest_sha256', 'source_files', 'instructions'}


def inventory(value):
    if type(value) is not dict or not value or len(value) >= MAX_MEMBERS:
        raise ValueError('Missing or excessive source archive inventory')
    validate_names(value)
    if any(type(digest) is not str or re.fullmatch('[a-f0-9]{64}', digest) is None for digest in value.values()):
        raise ValueError('Invalid source archive checksum')
    if MANIFEST_NAME in value or ARCHIVE_NAME in value:
        raise ValueError('Source archive must not recursively include its generated files')
    return value


def manifest_bytes(hashes):
    return (json.dumps(inventory(hashes), sort_keys=True, indent=2) + '\n').encode('utf-8')


def delivery(hashes):
    raw = manifest_bytes(hashes)
    return dict(delivery='same-package-source-archive', archive=ARCHIVE_NAME,
                manifest=MANIFEST_NAME, manifest_sha256=hashlib.sha256(raw).hexdigest(),
                source_files=len(hashes), instructions='SOURCE.txt')


def _info(name):
    info = zipfile.ZipInfo(name, (2020, 1, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (stat.S_IFREG | (0o755 if name.endswith('.sh') else 0o644)) << 16
    info.compress_type = zipfile.ZIP_STORED
    return info


def create(destination, root, hashes):
    """Copy only the already allowlisted exact closure; never include this ZIP."""
    hashes = inventory(hashes)
    root, destination = Path(root), Path(destination)
    raw = manifest_bytes(hashes)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError('Source archive manifest exceeds its byte limit')
    total = len(raw)
    with zipfile.ZipFile(destination, 'x', compression=zipfile.ZIP_STORED) as archive:
        for name, expected in sorted(hashes.items()):
            path = root / name
            size = path.stat().st_size
            total += size
            if size > MAX_MEMBER_BYTES or total > MAX_TOTAL_BYTES:
                raise ValueError('Source archive exceeds its size limit')
            digest = hashlib.sha256()
            copied = 0
            with path.open('rb') as source, archive.open(_info(name), 'w') as output:
                while chunk := source.read(1024 * 1024):
                    copied += len(chunk)
                    if copied > MAX_MEMBER_BYTES or copied > size:
                        raise ValueError('Source changed while archiving: ' + name)
                    digest.update(chunk)
                    output.write(chunk)
            if copied != size or digest.hexdigest() != expected:
                raise ValueError('Source changed while archiving: ' + name)
        archive.writestr(_info(MANIFEST_NAME), raw)
    return delivery(hashes)


def require_patcher_projection(full_hashes, selected, read):
    """Preserve the standalone patcher's literal source closure byte for byte."""
    declaration = 'src/scriptneko/game_patches/source_delivery.py'
    if declaration not in full_hashes:
        from source_snapshot import optional_patcher_file
        if any(optional_patcher_file(name) for name in full_hashes):
            raise ValueError('Optional installer lacks its base source declaration')
        return
    from release_materials import _constants
    raw = read(declaration, MAX_PATCHER_DECLARATION_BYTES)
    if type(raw) is not bytes or len(raw) > MAX_PATCHER_DECLARATION_BYTES:
        raise ValueError('Patcher source declaration exceeds its byte limit')
    names = _constants(raw).get('SOURCE_FILES')
    if not isinstance(names, tuple) or not names or not all(isinstance(name, str) for name in names):
        raise ValueError('Invalid explicit patcher source closure')
    if any(name not in full_hashes or selected.get(name) != name for name in names):
        raise ValueError('Runtime projection must preserve the exact patcher source closure')
    from patcher_companion_release_check import ADDED, BINDING, COMPANION_PINS, DISTANT_PATCHER_RESOURCES, check
    if COMPANION_PINS in full_hashes and selected.get(COMPANION_PINS) != COMPANION_PINS:
        raise ValueError('Runtime projection must preserve the companion source declaration')
    companion = check(full_hashes, read)
    if companion is not None and any(selected.get(name) != name
            for name in (ADDED, BINDING, *DISTANT_PATCHER_RESOURCES)):
        raise ValueError('Runtime projection must preserve the optional Distant patcher materials')
    return companion


def require_additional_patcher_projections(full_hashes, selected, read):
    from patcher_companion_release_check import ADDITIONAL_PATCHERS

    companions = {}
    for key, verify, source, binding, resources in ADDITIONAL_PATCHERS:
        companion = verify(full_hashes, read)
        sources = (source,) if isinstance(source, str) else source
        if companion is not None and any(selected.get(name) != name for name in (*sources, binding, *resources)):
            raise ValueError(f'Runtime projection must preserve the optional installer materials for {key}')
        companions[key] = companion
    return companions


class SourceArchive:
    """One validated read-only source capsule, with no filesystem extraction."""
    def __init__(self, path, expected):
        self.archive = None
        try:
            self.archive = zipfile.ZipFile(path)
            self._verify(expected)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError) as error:
            self.close()
            raise ValueError('Invalid source archive') from error
        except BaseException:
            self.close()
            raise

    def _verify(self, expected):
        if (type(expected) is not dict or set(expected) != DELIVERY_FIELDS
                or expected['delivery'] != 'same-package-source-archive'
                or expected['archive'] != ARCHIVE_NAME or expected['manifest'] != MANIFEST_NAME
                or expected['instructions'] != 'SOURCE.txt'
                or type(expected['source_files']) is not int or not 0 < expected['source_files'] < MAX_MEMBERS
                or type(expected['manifest_sha256']) is not str
                or re.fullmatch('[a-f0-9]{64}', expected['manifest_sha256']) is None):
            raise ValueError('Invalid source archive delivery metadata')
        members = self.archive.infolist()
        if not 1 < len(members) <= MAX_MEMBERS:
            raise ValueError('Missing or excessive source archive members')
        if any(info.orig_filename != info.filename for info in members):
            raise ValueError('Unsafe normalized source archive path')
        names = [info.filename for info in members]
        validate_names(names)
        if MANIFEST_NAME not in names:
            raise ValueError('Missing source archive manifest')
        if sum(info.file_size for info in members) > MAX_TOTAL_BYTES:
            raise ValueError('Source archive exceeds its total size limit')
        for info in members:
            limit = MAX_MANIFEST_BYTES if info.filename == MANIFEST_NAME else MAX_MEMBER_BYTES
            if (info.is_dir() or info.flag_bits & 1 or info.file_size > limit
                    or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG)
                    or info.external_attr & 0x10):
                raise ValueError('Unsafe source archive member type, encryption or size')
        raw = self._read(MANIFEST_NAME, MAX_MANIFEST_BYTES)
        if hashlib.sha256(raw).hexdigest() != expected['manifest_sha256']:
            raise ValueError('Source archive manifest checksum differs')
        def unique(pairs):
            result = {}
            for name, digest in pairs:
                if name in result:
                    raise ValueError('Duplicate source archive manifest key')
                result[name] = digest
            return result
        self.files = inventory(json.loads(raw, object_pairs_hook=unique))
        if len(self.files) != expected['source_files'] or set(names) != set(self.files) | {MANIFEST_NAME}:
            raise ValueError('Source archive members differ from its full source manifest')
        self._digests = {}
        for name, digest in self.files.items():
            with self.archive.open(name) as stream:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            if actual != digest:
                raise ValueError('Source archive member changed: ' + name)
            self._digests[name] = actual

    def _read(self, name, maximum):
        info = self.archive.getinfo(name)
        if info.file_size > maximum:
            raise ValueError('Source archive read exceeds its byte limit')
        with self.archive.open(info) as stream:
            raw = stream.read(maximum + 1)
        if len(raw) > maximum:
            raise ValueError('Source archive read exceeds its byte limit')
        return raw

    def read(self, name, maximum=MAX_MEMBER_BYTES):
        if name not in self.files:
            raise ValueError('Source archive member is not allowlisted: ' + name)
        raw = self._read(name, maximum)
        if hashlib.sha256(raw).hexdigest() != self.files[name]:
            raise ValueError('Source archive member changed: ' + name)
        return raw

    def digest(self, name):
        if name not in self._digests:
            raise ValueError('Source archive member is not allowlisted: ' + name)
        return self._digests[name]

    def close(self):
        if self.archive is not None:
            self.archive.close()

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        self.close()
