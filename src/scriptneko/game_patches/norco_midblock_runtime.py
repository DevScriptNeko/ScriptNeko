# SPDX-License-Identifier: GPL-3.0-only
"""Check the NORCO 1.12 stock-relative runtime and its corresponding source."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from scriptneko.game_library.paths import GameLibraryPathError, open_readonly

from . import midblock_window, short_resize_stock_delta
from .companion_source import source_matches
from .delta import ALGORITHM
from .distant_runtime_resource import from_directory
from .errors import PatchError
from .reader import hash_stream, require, strict_json, validate_manifest
from .source_delivery import (GENERATED_SOURCE_FILES,MAX_SOURCE_BYTES,MAX_UNPACKED_BYTES,SOURCE_FILES,
                              SOURCE_NAME,evidence)


RUNTIME = '1.12.0'
DIRECTORY = 'static/runtime/game-patcher/midblock-growth-v112'
BASE = 'src/scriptneko/game_patches/'
ADDED = {BASE+'short_resize_stock_delta.py',BASE+'midblock_window.py'}
REPLACED = frozenset(BASE+name for name in ('__init__.py','reader.py','install.py','source_delivery.py'))
CLOSURE = frozenset(SOURCE_FILES)|ADDED


def validate_companion_manifest(manifest):
    require(manifest['runtime_version']==RUNTIME)
    widths = {codec.ALGORITHM:codec for codec in (short_resize_stock_delta,midblock_window)}
    ordinary = []
    for row in manifest['files']:
        payload = row['payload']
        codec = widths.get(payload['algorithm']) if payload else None
        if codec is not None:
            require(codec.valid_sizes(row['original']['size'],row['output']['size'])
                    and type(payload['size']) is int and 0<=payload['size']<=codec.MAX_WIRE)
            row = dict(row,payload=dict(payload,algorithm=ALGORITHM))
        ordinary.append(row)
    validate_manifest(dict(manifest,runtime_version='1.7.0',files=ordinary))
    return manifest


def check_source(root,raw,receipt):
    with ZipFile(BytesIO(raw)) as archive:
        members = archive.infolist()
        paths = {entry.filename for entry in members}
        require(len(members)==len(paths) and paths==CLOSURE|GENERATED_SOURCE_FILES
                and sum(item.file_size for item in members)<=MAX_UNPACKED_BYTES
                and all(not item.is_dir() and not item.flag_bits&1 and item.file_size<=MAX_SOURCE_BYTES
                        for item in members),'runtime_unavailable')
        manifest = strict_json(archive.read('SOURCE_MANIFEST.json'))
        files = manifest['files']
        require(manifest['format']==1 and manifest['runtime_version']==RUNTIME
                and set(files)==CLOSURE|{'THIRD_PARTY_LICENSES.txt'},'runtime_unavailable')
        fingerprint = sha256()
        for name in sorted(CLOSURE):
            source = evidence(archive.read(name))
            require(source==files[name],'runtime_unavailable')
            if name not in REPLACED:
                host = evidence((root / name).read_bytes())
                require(source_matches(name, source, host, receipt['source_fingerprint']),
                        'runtime_unavailable')
            fingerprint.update(name.encode('utf-8')+b'\0'+bytes.fromhex(source['sha256'])+b'\n')
        notice = {'size':receipt['license_size'],'sha256':receipt['license_sha256']}
        require(notice==files['THIRD_PARTY_LICENSES.txt']==evidence(archive.read('THIRD_PARTY_LICENSES.txt'))
                and manifest['source_fingerprint']==receipt['source_fingerprint']==fingerprint.hexdigest(),
                'runtime_unavailable')


def resource(root):
    root = Path(root)
    folder = root/DIRECTORY
    try:
        binding = strict_json(Path(__file__).with_name('norco_midblock_runtime_binding.json').read_bytes())
        require(set(binding)=={'receipt_sha256','qualified_source_sha256','source_fingerprint'},'runtime_unavailable')
        raw_receipt = from_directory(folder,'runtime.json',16*1024)
        require(sha256(raw_receipt).hexdigest()==binding['receipt_sha256'],'runtime_unavailable')
        receipt = strict_json(raw_receipt)
        require(receipt['schema_version']==1 and receipt['runtime_version']==RUNTIME
                and receipt['platform']=='windows-x86_64' and receipt['executable']=='ScriptNekoPatcher.exe'
                and receipt['source_bundle']==SOURCE_NAME and receipt['source_bundle_sha256']==binding['qualified_source_sha256']
                and receipt['source_fingerprint']==binding['source_fingerprint'],'runtime_unavailable')
        source = from_directory(folder,SOURCE_NAME,MAX_SOURCE_BYTES)
        require(evidence(source)=={'size':receipt['source_bundle_size'],'sha256':receipt['source_bundle_sha256']},
                'runtime_unavailable')
        check_source(root,source,receipt)
        with open_readonly(folder,receipt['executable'],prevent_changes=True,writable_parents=True) as stream:
            actual = hash_stream(stream,100*1024**2)
        require(actual=={name:receipt[name] for name in ('size','sha256')},'runtime_unavailable')
        return folder/receipt['executable'],actual
    except (BadZipFile,OSError,KeyError,TypeError,ValueError,GameLibraryPathError) as failure:
        raise PatchError('runtime_unavailable') from failure
