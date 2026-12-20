# SPDX-License-Identifier: GPL-3.0-only
"""Verify the Nightshade patcher companion and its exact corresponding source."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from scriptneko.game_library.paths import GameLibraryPathError, open_readonly

from . import midblock_shrink, norco_midblock_runtime
from .companion_source import source_matches
from .delta import ALGORITHM
from .distant_runtime_resource import from_directory
from .errors import PatchError
from .reader import hash_stream, require, strict_json
from .source_delivery import (
    GENERATED_SOURCE_FILES, MAX_SOURCE_BYTES, MAX_UNPACKED_BYTES, SOURCE_NAME, evidence,
)


RUNTIME = '1.13.0'
DIRECTORY = 'static/runtime/game-patcher/midblock-shrink-v113'
BINDING = 'nightshade_shrink_runtime_binding.json'
CLOSURE = norco_midblock_runtime.CLOSURE | {'src/scriptneko/game_patches/midblock_shrink.py'}


def validate_companion_manifest(manifest):
    require(manifest['runtime_version'] == RUNTIME)
    ordinary, has_shrink = [], False
    for row in manifest['files']:
        payload = row['payload']
        if payload and payload['algorithm'] == midblock_shrink.ALGORITHM:
            require(midblock_shrink.valid_sizes(row['original']['size'], row['output']['size'])
                    and type(payload['size']) is int and 0 <= payload['size'] <= midblock_shrink.MAX_WIRE)
            has_shrink = True
            row = dict(row, payload=dict(payload, algorithm=ALGORITHM))
        ordinary.append(row)
    require(has_shrink)
    norco_midblock_runtime.validate_companion_manifest(
        dict(manifest, runtime_version=norco_midblock_runtime.RUNTIME, files=ordinary)
    )
    return manifest


def check_source(root, raw, receipt, notices):
    with ZipFile(BytesIO(raw)) as archive:
        rows = archive.infolist()
        require(len(rows) == len(CLOSURE | GENERATED_SOURCE_FILES)
                and {row.filename for row in rows} == CLOSURE | GENERATED_SOURCE_FILES
                and sum(row.file_size for row in rows) <= MAX_UNPACKED_BYTES
                and all(not row.is_dir() and not row.flag_bits & 1 and row.file_size <= MAX_SOURCE_BYTES
                        for row in rows), 'runtime_unavailable')
        manifest = strict_json(archive.read('SOURCE_MANIFEST.json'))
        source_records = manifest['files']
        require(manifest['format'] == 1 and manifest['runtime_version'] == RUNTIME
                and set(source_records) == CLOSURE | {'THIRD_PARTY_LICENSES.txt'}, 'runtime_unavailable')
        fingerprint = sha256()
        for name in sorted(CLOSURE):
            member = evidence(archive.read(name))
            require(member == source_records[name], 'runtime_unavailable')
            if name not in norco_midblock_runtime.REPLACED:
                host = evidence((root / name).read_bytes())
                require(source_matches(name, member, host, receipt['source_fingerprint']),
                        'runtime_unavailable')
            fingerprint.update(name.encode() + b'\0' + bytes.fromhex(member['sha256']) + b'\n')
        require(archive.read('THIRD_PARTY_LICENSES.txt') == notices
                and source_records['THIRD_PARTY_LICENSES.txt'] == evidence(notices)
                and manifest['source_fingerprint'] == receipt['source_fingerprint'] == fingerprint.hexdigest(),
                'runtime_unavailable')


def resource(root):
    root = Path(root)
    folder = root/DIRECTORY
    try:
        binding = strict_json(Path(__file__).with_name(BINDING).read_bytes())
        require(set(binding) == {'receipt_sha256', 'qualified_source_sha256', 'source_fingerprint'},
                'runtime_unavailable')
        raw = from_directory(folder, 'runtime.json', 16 * 1024)
        require(sha256(raw).hexdigest() == binding['receipt_sha256'], 'runtime_unavailable')
        receipt = strict_json(raw)
        require(receipt['schema_version'] == 1 and receipt['runtime_version'] == RUNTIME
                and receipt['platform'] == 'windows-x86_64' and receipt['executable'] == 'ScriptNekoPatcher.exe'
                and receipt['source_bundle'] == SOURCE_NAME
                and receipt['source_bundle_sha256'] == binding['qualified_source_sha256']
                and receipt['source_fingerprint'] == binding['source_fingerprint'], 'runtime_unavailable')
        source = from_directory(folder, SOURCE_NAME, MAX_SOURCE_BYTES)
        notice = from_directory(folder, 'THIRD_PARTY_LICENSES.txt', 2 * 1024**2)
        require(evidence(source) == {'size': receipt['source_bundle_size'], 'sha256': receipt['source_bundle_sha256']}
                and evidence(notice) == {'size': receipt['license_size'], 'sha256': receipt['license_sha256']},
                'runtime_unavailable')
        check_source(root, source, receipt, notice)
        with open_readonly(folder, receipt['executable'], prevent_changes=True, writable_parents=True) as stream:
            actual = hash_stream(stream, 100 * 1024**2)
        require(actual == {name: receipt[name] for name in ('size', 'sha256')}, 'runtime_unavailable')
        return folder/receipt['executable'], actual
    except (BadZipFile, OSError, KeyError, TypeError, ValueError, GameLibraryPathError) as failure:
        raise PatchError('runtime_unavailable') from failure
