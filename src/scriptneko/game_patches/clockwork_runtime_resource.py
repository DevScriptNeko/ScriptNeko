# SPDX-License-Identifier: GPL-3.0-only
"""Host-only binding for the optional Distant stock-copy installer."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from scriptneko.game_library.paths import GameLibraryPathError, open_readonly

from . import clockwork_exact_delta as delta
from .companion_source import source_matches
from .delta import ALGORITHM
from .errors import PatchError
from .reader import hash_stream, require, strict_json, validate_manifest
from .source_delivery import (
    GENERATED_SOURCE_FILES, MAX_SOURCE_BYTES, MAX_UNPACKED_BYTES, SOURCE_FILES, SOURCE_NAME, evidence,
)


COMPANION = 'static/runtime/game-patcher/clockwork-stock-copy-v19'
REPLACED = frozenset('src/scriptneko/game_patches/' + name for name in
                     ('__init__.py', 'reader.py', 'install.py', 'source_delivery.py'))
ADDED = 'src/scriptneko/game_patches/distant_exact_delta.py'
DEPENDENCIES = frozenset(SOURCE_FILES) - REPLACED


def selected(profile, plan, outputs):
    marked = []
    target = profile['profile_id'], profile['version']
    for source in plan['files']:
        row = outputs[source['name']]
        approved = 'clockwork_stock_exact_extents' in row
        stock = {key: source[key] for key in ('size', 'sha256')}
        if delta.governed(*target, source['name'], source['path']) and any(row[key] != stock[key] for key in stock):
            require(approved, 'invalid_outputs')
        if approved:
            require(type(row['clockwork_stock_exact_extents']) is tuple and bool(row['clockwork_stock_exact_extents'])
                    and delta.applies(*target,source['name'],source['path'],stock,row['size']), 'invalid_outputs')
            marked.append(source['name'])
    require(len(marked) == len(set(marked)) <= delta.lane_limit(*target), 'invalid_outputs')
    return bool(marked)


def validate_companion_manifest(manifest, *, provisional=False):
    require(manifest['runtime_version'] == delta.RUNTIME)
    managed = delta.check_managed_manifest(manifest['profile'], manifest['files'], manifest['runtime_version'], provisional=provisional)
    def project(row):
        return dict(row, payload=dict(row['payload'], algorithm=ALGORITHM)) if row in managed else row
    validate_manifest(dict(manifest, runtime_version='1.7.0', files=[project(row) for row in manifest['files']]))
    return manifest


def from_directory(directory, name, maximum):
    with open_readonly(directory, name, prevent_changes=True, writable_parents=True) as stream:
        raw = stream.read(maximum + 1)
    require(0 < len(raw) <= maximum, 'runtime_unavailable')
    return raw


def source_closure(root, raw, receipt):
    closure = set(SOURCE_FILES) | {ADDED}
    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        paths = {entry.filename for entry in entries}
        require(len(entries) == len(paths) and paths == closure | GENERATED_SOURCE_FILES
                and sum(entry.file_size for entry in entries) <= MAX_UNPACKED_BYTES
                and all(not entry.is_dir() and not entry.flag_bits & 1 and entry.file_size <= MAX_SOURCE_BYTES
                        for entry in entries), 'runtime_unavailable')
        manifest = strict_json(archive.read('SOURCE_MANIFEST.json'))
        files = manifest['files']
        require(manifest['format'] == 1 and manifest['runtime_version'] == delta.RUNTIME
                and set(files) == closure | {'THIRD_PARTY_LICENSES.txt'}, 'runtime_unavailable')
        digest = sha256()
        for name in sorted(closure):
            data = archive.read(name)
            entry = evidence(data)
            require(entry == files[name], 'runtime_unavailable')
            if name in DEPENDENCIES or name == ADDED:
                host_name = name if name != ADDED else 'src/scriptneko/game_patches/clockwork_exact_delta.py'
                host = evidence((root / host_name).read_bytes())
                require(source_matches(name, entry, host, receipt['source_fingerprint']),
                        'runtime_unavailable')
            digest.update(name.encode('utf-8') + b'\0' + bytes.fromhex(entry['sha256']) + b'\n')
        notice = {'size': receipt['license_size'], 'sha256': receipt['license_sha256']}
        require(evidence(archive.read('THIRD_PARTY_LICENSES.txt')) == files['THIRD_PARTY_LICENSES.txt'] == notice
                and digest.hexdigest() == manifest['source_fingerprint'] == receipt['source_fingerprint'],
                'runtime_unavailable')


def resource(root):
    directory = root / COMPANION
    try:
        binding_path = Path(__file__).with_name('clockwork_runtime_binding.json')
        binding = strict_json(binding_path.read_bytes())
        require(set(binding) == {'receipt_sha256', 'qualified_source_sha256', 'source_fingerprint'},
                'runtime_unavailable')
        receipt_raw = from_directory(directory, 'runtime.json', 16384)
        require(sha256(receipt_raw).hexdigest() == binding['receipt_sha256'], 'runtime_unavailable')
        receipt = strict_json(receipt_raw)
        require(receipt['schema_version'] == 1 and receipt['runtime_version'] == delta.RUNTIME
                and receipt['platform'] == 'windows-x86_64' and receipt['executable'] == 'ScriptNekoPatcher.exe'
                and receipt['source_bundle'] == SOURCE_NAME
                and receipt['source_bundle_sha256'] == binding['qualified_source_sha256']
                and receipt['source_fingerprint'] == binding['source_fingerprint'], 'runtime_unavailable')
        derivative = from_directory(directory, SOURCE_NAME, MAX_SOURCE_BYTES)
        require(evidence(derivative) == {'size': receipt['source_bundle_size'],
                                       'sha256': receipt['source_bundle_sha256']}, 'runtime_unavailable')
        source_closure(root, derivative, receipt)
        with open_readonly(directory, receipt['executable'], prevent_changes=True, writable_parents=True) as stream:
            actual = hash_stream(stream, 100 * 1024**2)
        require(actual == {key: receipt[key] for key in ('size', 'sha256')}, 'runtime_unavailable')
        return directory / receipt['executable'], actual
    except (BadZipFile, OSError, KeyError, TypeError, ValueError, GameLibraryPathError) as error:
        raise PatchError('runtime_unavailable') from error
