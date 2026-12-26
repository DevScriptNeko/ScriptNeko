"""Verify scoped, exact-byte dependency evidence without network or app imports.

The reviewed record is curated release input, not a legal/ownership guarantee.
Changing a runtime or a required material requires an explicit updated review.
SPDX-License-Identifier: GPL-3.0-only
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from distribution_layout import safe_name, validate_names

REVIEW_PATH = 'docs/licenses/OFFLINE_DEPENDENCY_REVIEW_1.1.0.json'
V101_REVIEW_PATH = 'docs/licenses/OFFLINE_DEPENDENCY_REVIEW_1.0.1.json'
V1_REVIEW_PATH = 'docs/licenses/OFFLINE_DEPENDENCY_REVIEW_1.0.0.json'
RC1_REVIEW_PATH = 'docs/licenses/OFFLINE_DEPENDENCY_REVIEW_1.0.0rc1.json'
LEGACY_REVIEW_PATH = 'docs/licenses/OFFLINE_DEPENDENCY_REVIEW_2026-10-26.json'
WINDOWS_REVIEW_PATH = 'docs/licenses/WINDOWS_DEPENDENCY_REVIEW_1.1.0.json'
V101_WINDOWS_REVIEW_PATH = 'docs/licenses/WINDOWS_DEPENDENCY_REVIEW_1.0.1.json'
V1_WINDOWS_REVIEW_PATH = 'docs/licenses/WINDOWS_DEPENDENCY_REVIEW_1.0.0.json'
RC1_WINDOWS_REVIEW_PATH = 'docs/licenses/WINDOWS_DEPENDENCY_REVIEW_1.0.0rc1.json'
STATUS = 'scoped-requirements-verified'
TARGETS = frozenset({'windows-x86_64', 'linux-x86_64'})
COMBINED_REVIEWS = (REVIEW_PATH, V101_REVIEW_PATH, V1_REVIEW_PATH, RC1_REVIEW_PATH, LEGACY_REVIEW_PATH)
WINDOWS_REVIEWS = (WINDOWS_REVIEW_PATH, V101_WINDOWS_REVIEW_PATH, V1_WINDOWS_REVIEW_PATH, RC1_WINDOWS_REVIEW_PATH)
REVIEW_TARGETS = {path: TARGETS for path in COMBINED_REVIEWS}
REVIEW_TARGETS.update({path: frozenset({'windows-x86_64'}) for path in WINDOWS_REVIEWS})
MAX_RECORD_BYTES = 1024 * 1024
MAX_RUNTIME_BYTES = 32 * 1024 * 1024
FIELDS = {'schema_version', 'status', 'review_id', 'legal_guarantee', 'open_gates',
          'materials', 'targets', 'resolved_gates'}
SHA = re.compile(r'[a-f0-9]{64}')
IDENTITY = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}')
PACKAGE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')


def _json(raw, limit):
    if not isinstance(raw, bytes) or len(raw) > limit:
        raise ValueError('Dependency review JSON exceeds its byte limit')

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate dependency review JSON key')
            result[key] = value
        return result

    def constant(_value):
        raise ValueError('Non-finite dependency review JSON number')

    value = json.loads(raw, object_pairs_hook=unique, parse_constant=constant)
    if type(value) is not dict:
        raise ValueError('Expected dependency review JSON object')
    return value


def _hashes(value, label):
    if type(value) is not dict or not value or len(value) > 100000:
        raise ValueError('Missing or excessive ' + label + ' inventory')
    validate_names(value)
    if any(type(digest) is not str or SHA.fullmatch(digest) is None for digest in value.values()):
        raise ValueError('Invalid ' + label + ' checksum')
    return value


def _version(value):
    return (type(value) is str and 0 < len(value) <= 200
            and all(32 < ord(character) < 127 for character in value))


def _versions(value):
    if type(value) is not dict or not value:
        raise ValueError('Invalid reviewed package versions')
    result = {}
    for name, version in value.items():
        if type(name) is not str or PACKAGE.fullmatch(name) is None or not _version(version):
            raise ValueError('Invalid reviewed package versions')
        normalized = re.sub(r'[-_.]+', '-', name).lower()
        if normalized in result:
            raise ValueError('Duplicate normalized reviewed package identity')
        result[normalized] = version
    return result


def _record(raw, path=REVIEW_PATH):
    if path not in REVIEW_TARGETS:
        raise ValueError('Unknown dependency review scope')
    record = _json(raw, MAX_RECORD_BYTES)
    if (set(record) != FIELDS or type(record['schema_version']) is not int
            or record['schema_version'] != 1 or record['status'] != STATUS
            or record['legal_guarantee'] is not False
            or type(record['review_id']) is not str
            or IDENTITY.fullmatch(record['review_id']) is None):
        raise ValueError('Invalid scoped dependency review record')
    if type(record['open_gates']) is not list or record['open_gates']:
        raise ValueError('Dependency review still has open gates')
    materials = _hashes(record['materials'], 'dependency review material')
    if path in materials:
        raise ValueError('Dependency review cannot hash itself as a material')
    targets = record['targets']
    if type(targets) is not dict or set(targets) != REVIEW_TARGETS[path]:
        raise ValueError('Dependency review must bind the exact runtime targets')
    for target in targets.values():
        if (type(target) is not dict
                or set(target) != {'runtime_manifest_sha256', 'required_files', 'package_versions'}
                or type(target['runtime_manifest_sha256']) is not str
                or SHA.fullmatch(target['runtime_manifest_sha256']) is None):
            raise ValueError('Invalid dependency review runtime binding')
        required = _hashes(target['required_files'], 'required runtime material')
        if 'RUNTIME.json' in required:
            raise ValueError('Runtime manifest must use its dedicated review binding')
        _versions(target['package_versions'])
    gates = record['resolved_gates']
    if type(gates) is not list or not gates or len(gates) > 10000:
        raise ValueError('Dependency review needs explicit closed decisions')
    identities = set()
    for gate in gates:
        if (type(gate) is not dict or set(gate) != {'id', 'status', 'evidence'}
                or type(gate['id']) is not str or IDENTITY.fullmatch(gate['id']) is None
                or gate['id'] in identities or gate['status'] != 'closed'):
            raise ValueError('Invalid or unresolved dependency review decision')
        evidence = gate['evidence']
        if (type(evidence) is not list or not evidence
                or any(type(name) is not str or name not in materials for name in evidence)
                or len(set(evidence)) != len(evidence)):
            raise ValueError('Dependency review decision lacks its listed source evidence')
        identities.add(gate['id'])
    return record


def _file(root, name):
    path = root.joinpath(*safe_name(name).parts)
    parent = root
    try:
        for index, part in enumerate(path.relative_to(root).parts):
            parent = parent / part
            data = os.stat(parent, follow_symlinks=False)
            if (stat.S_ISLNK(data.st_mode)
                    or getattr(data, 'st_file_attributes', 0)
                    & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)):
                raise ValueError('Dependency review material must not be a link')
            last = index == len(path.relative_to(root).parts) - 1
            if not (stat.S_ISREG(data.st_mode) if last else stat.S_ISDIR(data.st_mode)):
                raise ValueError('Unexpected dependency review material type')
    except OSError as error:
        raise ValueError('Missing dependency review material: ' + name) from error
    return path


def _hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


@dataclass(frozen=True)
class VerifiedReview:
    """Immutable exact record bytes returned after source membership checks."""
    raw: bytes
    path: str = REVIEW_PATH


def metadata(review):
    if not isinstance(review, VerifiedReview):
        raise ValueError('Use a verified dependency review')
    record = _record(review.raw, review.path)
    return dict(review_id=record['review_id'], status=record['status'],
                record_path=review.path, record_sha256=hashlib.sha256(review.raw).hexdigest(),
                legal_guarantee=False)


def verify_source(root, source_hashes, *, review_path=REVIEW_PATH):
    """Require the record and each exact material in the delivered source tree."""
    root = Path(root).resolve()
    def read(name, maximum):
        path = _file(root, name)
        if path.stat().st_size > maximum:
            raise ValueError('Dependency review JSON exceeds its byte limit')
        return path.read_bytes()
    return verify_source_reader(source_hashes, read, lambda name: _hash(_file(root, name)),
                                review_path=review_path)


def verify_source_reader(source_hashes, read, digest, *, review_path=REVIEW_PATH):
    """Check the same source evidence through a bounded, non-executing reader.

    The archive caller independently validates all members and their hashes;
    filesystem callers retain the existing no-link/type checks above.
    """
    source = _hashes(source_hashes, 'source')
    if review_path not in REVIEW_TARGETS or review_path not in source:
        raise ValueError('Missing allowlisted dependency review record')
    raw = read(review_path, MAX_RECORD_BYTES)
    if type(raw) is not bytes or len(raw) > MAX_RECORD_BYTES:
        raise ValueError('Dependency review JSON exceeds its byte limit')
    if hashlib.sha256(raw).hexdigest() != source[review_path]:
        raise ValueError('Dependency review record changed from delivered source')
    record = _record(raw, review_path)
    for name, expected in record['materials'].items():
        if source.get(name) != expected:
            raise ValueError('Dependency review material is not in the exact delivered source: ' + name)
        if digest(name) != expected:
            raise ValueError('Dependency review material changed: ' + name)
    return VerifiedReview(raw, review_path)


def bind_runtime(target, manifest, raw, review):
    """Bind one unchanged runtime manifest, member hashes and package identities.

    The builder/verifier separately hashes actual runtime member bytes. This
    function does not replace that check or execute upstream build material.
    """
    if type(target) is not str or target not in TARGETS or not isinstance(review, VerifiedReview):
        raise ValueError('Unknown or unreviewed runtime target')
    record = _record(review.raw, review.path)
    if target not in record['targets']:
        raise ValueError('Unknown or unreviewed runtime target')
    expected = record['targets'][target]
    parsed = _json(raw, MAX_RUNTIME_BYTES)
    if type(manifest) is not dict or parsed != manifest:
        raise ValueError('Runtime manifest bytes and parsed metadata disagree')
    if hashlib.sha256(raw).hexdigest() != expected['runtime_manifest_sha256']:
        raise ValueError('Runtime manifest is not bound by the dependency review')
    if manifest.get('target') != target:
        raise ValueError('Reviewed runtime target differs')
    files = _hashes(manifest.get('files'), 'runtime')
    notices = manifest.get('notices')
    if (type(notices) is not list or not notices
            or any(type(name) is not str or name not in files for name in notices)
            or len(set(notices)) != len(notices)):
        raise ValueError('Reviewed runtime notice inventory is incomplete')
    for name, digest in expected['required_files'].items():
        if files.get(name) != digest:
            raise ValueError('Required reviewed runtime material changed or missing: ' + name)
    packages = manifest.get('packages')
    if type(packages) is not list or not packages:
        raise ValueError('Reviewed runtime package inventory is incomplete')
    versions = {}
    for row in packages:
        if (type(row) is not dict or type(row.get('name')) is not str
                or re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', row['name']) is None
                or not _version(row.get('version'))):
            raise ValueError('Invalid runtime package identity')
        name = re.sub(r'[-_.]+', '-', row['name']).lower()
        if name in versions:
            raise ValueError('Duplicate normalized runtime package identity')
        versions[name] = row['version']
    reviewed = _versions(expected['package_versions'])
    if (any(versions.get(name) != version for name, version in reviewed.items())
            or review.path != LEGACY_REVIEW_PATH and versions != reviewed):
        raise ValueError('Runtime package version is not covered by dependency review')
    return dict(target=target, runtime_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                required_files=len(expected['required_files']), package_versions=expected['package_versions'])
