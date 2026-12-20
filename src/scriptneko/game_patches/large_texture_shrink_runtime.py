# SPDX-License-Identifier: GPL-3.0-only
"""The sealed Eliza companion for installer changes below an output block."""

from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from scriptneko.game_library.paths import GameLibraryPathError, open_readonly
from scriptneko.game_patches import midblock_shrink, nightshade_shrink_runtime, norco_midblock_runtime
from scriptneko.game_patches.delta import ALGORITHM as BLOCK_DELTA
from scriptneko.game_patches.distant_runtime_resource import from_directory
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream, require, strict_json
from scriptneko.game_patches.source_delivery import MAX_SOURCE_BYTES, SOURCE_NAME, evidence

from . import large_texture_shrink_transport as transport, short_stock_large_growth as growth


RUNTIME = '1.22.0'
DIRECTORY = 'static/runtime/game-patcher/eliza-tex-growth-shrink-v122'
BINDING = 'eliza_large_shrink_runtime_binding.json'
TRANSPORT_PATH = 'src/scriptneko/game_patches/large_texture_shrink_transport.py'


def validate_companion_manifest(manifest):
    require(manifest['runtime_version'] == RUNTIME)
    rows = []
    advanced = False
    shrink = False
    for row in manifest['files']:
        payload = row['payload']
        codec = {item.ALGORITHM: item for item in (transport, growth)}.get(payload['algorithm']) if payload else None
        if codec is not None:
            require(codec.valid_sizes(row['original']['size'], row['output']['size'])
                    and type(payload['size']) is int and 0 <= payload['size'] <= codec.MAX_WIRE
                    and (payload['size'] > 0 or payload['sha256'] == '0' * 64))
            row = dict(row, payload=dict(payload, algorithm=BLOCK_DELTA))
            advanced = True
        elif payload and payload['algorithm'] == midblock_shrink.ALGORITHM:
            shrink = True
        rows.append(row)
    require(advanced)
    earlier = nightshade_shrink_runtime if shrink else norco_midblock_runtime
    earlier.validate_companion_manifest(dict(manifest, runtime_version=earlier.RUNTIME, files=rows))
    return manifest


def resource(root):
    folder = Path(root) / DIRECTORY
    try:
        binding = strict_json(Path(__file__).with_name(BINDING).read_bytes())
        require(set(binding) == {'receipt_sha256', 'qualified_source_sha256', 'source_fingerprint'}, 'runtime_unavailable')
        raw = from_directory(folder, 'runtime.json', 16 * 1024)
        require(evidence(raw)['sha256'] == binding['receipt_sha256'], 'runtime_unavailable')
        receipt = strict_json(raw)
        require(receipt['schema_version'] == 1 and receipt['runtime_version'] == RUNTIME
                and receipt['platform'] == 'windows-x86_64' and receipt['executable'] == 'ScriptNekoPatcher.exe'
                and receipt['source_bundle'] == SOURCE_NAME and receipt['source_bundle_sha256'] == binding['qualified_source_sha256']
                and receipt['source_fingerprint'] == binding['source_fingerprint'], 'runtime_unavailable')
        source = from_directory(folder, SOURCE_NAME, MAX_SOURCE_BYTES)
        notices = from_directory(folder, 'THIRD_PARTY_LICENSES.txt', 2 * 1024**2)
        require(evidence(source) == {'size': receipt['source_bundle_size'], 'sha256': receipt['source_bundle_sha256']}
                and evidence(notices) == {'size': receipt['license_size'], 'sha256': receipt['license_sha256']}, 'runtime_unavailable')
        with ZipFile(BytesIO(source)) as archive:
            require(archive.read(TRANSPORT_PATH) == Path(transport.__file__).read_bytes()
                    and archive.read('src/scriptneko/game_patches/short_stock_large_growth.py') == Path(growth.__file__).read_bytes()
                    and archive.read('THIRD_PARTY_LICENSES.txt') == notices, 'runtime_unavailable')
        with open_readonly(folder, receipt['executable'], prevent_changes=True, writable_parents=True) as stream:
            actual = hash_stream(stream, 100 * 1024**2)
        require(actual == {key: receipt[key] for key in ('size', 'sha256')}, 'runtime_unavailable')
        return folder / receipt['executable'], actual
    except (BadZipFile, OSError, KeyError, TypeError, ValueError, GameLibraryPathError) as error:
        raise PatchError('runtime_unavailable') from error
