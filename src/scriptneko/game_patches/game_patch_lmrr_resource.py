# SPDX-License-Identifier: GPL-3.0-only
"""Load only the signed runtime dedicated to the optional two-value LMRR profile."""

from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from scriptneko.game_library.paths import GameLibraryPathError, open_readonly
from .companion_source import source_matches
from .errors import PatchError
from .lmrr_csv_derived import RUNTIME
from .reader import hash_stream, require, strict_json
from .source_delivery import GENERATED_SOURCE_FILES, MAX_SOURCE_BYTES, MAX_UNPACKED_BYTES, SOURCE_FILES, SOURCE_NAME, evidence


ROOT=Path(__file__).resolve().parents[3]
COMPANION='static/runtime/game-patcher/lmrr-english-two-csv-v114'
BINDING='src/scriptneko/game_patches/lmrr_english_csv_runtime_binding.json'
PKG='src/scriptneko/game_patches/'
ADDED={PKG+x+'.py' for x in ('lmrr_csv_derived','lmrr_csv_hash','lmrr_csv_lz4','lmrr_csv_native')}
REPLACED={PKG+x+'.py' for x in ('install','reader','source_delivery','__init__')}|{'src/scriptneko/game_application/native.py'}
CLOSURE=set(SOURCE_FILES)|ADDED


def exact_read(directory,path,cap):
    with open_readonly(directory,path,prevent_changes=True,writable_parents=True) as stream:
        raw=stream.read(cap+1)
    require(0<len(raw)<=cap,'runtime_unavailable')
    return raw


def verify_source(root,raw,receipt,binding):
    with ZipFile(BytesIO(raw)) as archive:
        entries=archive.infolist()
        paths={entry.filename for entry in entries}
        require(len(entries)==len(paths) and paths==CLOSURE|GENERATED_SOURCE_FILES
                and sum(entry.file_size for entry in entries)<=MAX_UNPACKED_BYTES
                and all(not entry.is_dir() and not entry.flag_bits & 1 and entry.file_size<=MAX_SOURCE_BYTES
                        for entry in entries),'runtime_unavailable')
        manifest=strict_json(archive.read('SOURCE_MANIFEST.json'))
        files=manifest['files']
        require(manifest['format']==1 and manifest['runtime_version']==RUNTIME
                and set(files)==CLOSURE|{'THIRD_PARTY_LICENSES.txt'},'runtime_unavailable')
        digest=sha256()
        for name in sorted(CLOSURE):
            body=archive.read(name)
            stamp=evidence(body)
            require(stamp==files[name],'runtime_unavailable')
            if name in REPLACED:
                require(stamp==binding['modified_source_members'][name],'runtime_unavailable')
            else:
                host = evidence((root / name).read_bytes())
                require(source_matches(name, stamp, host, receipt['source_fingerprint']),
                        'runtime_unavailable')
            digest.update(name.encode('utf-8')+b'\0'+bytes.fromhex(stamp['sha256'])+b'\n')
        notices=archive.read('THIRD_PARTY_LICENSES.txt')
        require(digest.hexdigest()==manifest['source_fingerprint']==receipt['source_fingerprint']
                and evidence(notices)==files['THIRD_PARTY_LICENSES.txt'],'runtime_unavailable')
        return notices


def resource(root=ROOT,local=None):
    local=root if local is None else local
    try:
        # Runtime and binding may be directed to an isolated source overlay in tests.
        directory=local/COMPANION
        binding=strict_json((local/BINDING).read_bytes())
        require(set(binding)=={'receipt_sha256','source_bundle_sha256','source_fingerprint','modified_source_members'}
                and set(binding['modified_source_members'])==REPLACED,'runtime_unavailable')
        receipt_data=exact_read(directory,'runtime.json',16384)
        require(sha256(receipt_data).hexdigest()==binding['receipt_sha256'],'runtime_unavailable')
        receipt=strict_json(receipt_data)
        require(receipt['schema_version']==1 and receipt['runtime_version']==RUNTIME
                and receipt['platform']=='windows-x86_64' and receipt['executable']=='ScriptNekoPatcher.exe'
                and receipt['source_bundle']==SOURCE_NAME and receipt['source_bundle_sha256']==binding['source_bundle_sha256']
                and receipt['source_fingerprint']==binding['source_fingerprint'],'runtime_unavailable')
        source=exact_read(directory,SOURCE_NAME,MAX_SOURCE_BYTES)
        require(evidence(source)=={'size':receipt['source_bundle_size'],'sha256':receipt['source_bundle_sha256']},'runtime_unavailable')
        notices=verify_source(root,source,receipt,binding)
        require(notices==exact_read(directory,'THIRD_PARTY_LICENSES.txt',MAX_SOURCE_BYTES)
                and evidence(notices)=={'size':receipt['license_size'],'sha256':receipt['license_sha256']},'runtime_unavailable')
        path=directory/receipt['executable']
        with open_readonly(directory,path.name,prevent_changes=True,writable_parents=True) as stream:
            actual=hash_stream(stream,100*1024**2)
        require(actual=={key:receipt[key] for key in ('sha256','size')},'runtime_unavailable')
        return path,actual,notices
    except (BadZipFile,OSError,KeyError,TypeError,ValueError,GameLibraryPathError) as error:
        raise PatchError('runtime_unavailable') from error
