# SPDX-License-Identifier: GPL-3.0-only
"""Apply a profile's prepared DDS files to its sealed native export."""
from collections import defaultdict
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from scriptneko.game_patches.nosleep_hdr_stock import supports as safe_roles_hdr
from . import game_patch_nosleep_cube as cubes
from .nosleep_hdr_sources import SOURCES
from .game_patch_nosleep_avc import supports_profile as supports_avc_profile


PREFIX = 'scriptneko-hdr'
MAX_NATIVE = 768*1024**2
PROVIDER = 'vn_unity_container'
CODEC = PROVIDER+':nosleep-hdr-capture'
PROFILES = {
    f'profile_nosleep_native_assets:{locale}-native-linked-hdr-v2'
    for locale in ('en','ja','zh_cn','zh_tw')
}


def selections(profile,plan,extras):
    by_name = {item['name']:item for item in plan['files']}
    result = defaultdict(dict)
    for item in extras:
        path = item['path'].split('/')
        if path[0].casefold() != PREFIX:
            continue
        identity, version = profile.get('profile_id'), profile.get('version')
        if not ((identity in PROFILES and version == '1.2.0')
                or supports_avc_profile(identity, version) or safe_roles_hdr(identity, version)):
            raise GameAssetError('lineage','Prepared HDR DDS files require an exact No Sleep HDR project')
        if len(path) != 4 or path[0] != PREFIX or path[1] not in SOURCES or not path[3].endswith('.dds'):
            raise GameAssetError('invalid','Use scriptneko-hdr/<bundle>/<native node>/<texture key>.dds')
        stock = SOURCES[path[1]]
        name = stock['name']
        baseline = by_name.get(name)
        if (baseline is None or baseline['path'] != name or baseline['sha256'] != stock['sha256']
                or baseline['size'] != stock['size']):
            raise GameAssetError('lineage','The selected HDR original was not captured in this project')
        key = path[2],path[3][:-4]
        row = next((entry for entry in stock['textures'] if (entry['node'],entry['key']) == key),None)
        if row is None or item['size'] != 148+row['complete'] or key in result[name]:
            raise GameAssetError('invalid','DDS size or texture key differs from the captured source')
        result[name][key] = item
    return result


def upload_bytes(item,checkpoint):
    path = Path(item['source'])
    with open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True) as source:
        data = bytearray()
        digest = sha256()
        remaining = item['size']
        while remaining:
            checkpoint()
            raw = source.read(min(65536,remaining))
            if not raw:
                break
            data.extend(raw)
            digest.update(raw)
            remaining -= len(raw)
        if remaining or source.read(1) or digest.hexdigest() != item['sha256']:
            raise GameAssetError('upload_changed','Prepared HDR DDS changed after upload')
    return data


@contextmanager
def _prepare_hdr(runtime,profile,plan,outputs,originals,extras,release_dir,checkpoint):
    groups = selections(profile,plan,extras)
    if not groups:
        yield outputs,extras
        return
    results, consumed = {}, set()
    by_name = {row['name']:row for row in outputs}
    with TemporaryDirectory(dir=release_dir,prefix='nosleep-hdr-') as scratch:
        room = Path(scratch)
        with runtime.plugins.operation(PROVIDER,invocation=_scope()) as provider:
            codec = provider.archive_codecs[CODEC]
            for number,(name,entries) in enumerate(sorted(groups.items())):
                checkpoint()
                table = SOURCES[name.rsplit('/',1)[1]]
                if sum(item['size'] for item in entries.values()) > 192*1024**2:
                    raise GameAssetError('limit','The prepared HDR textures exceed one bundle memory limit')
                original,current = Path(originals[name]),Path(by_name[name]['path'])
                uploads = {key:upload_bytes(item,checkpoint) for key,item in entries.items()}
                out = room/f'{number:04d}.bundle'
                with (open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as stock,
                      open_readonly(current.parent,current.name,prevent_changes=True,writable_parents=True) as base,
                      out.open('x+b') as merged):
                    expected = {key:by_name[name][key] for key in ('size','sha256')}
                    if hash_stream(base,MAX_NATIVE,checkpoint=checkpoint) != expected:
                        raise GameAssetError('output_changed','The normal native export changed before HDR preparation')
                    changed = codec.merge_dds(stock,base,merged,table['textures'],uploads,checkpoint)
                    if changed:
                        merged.seek(0)
                        evidence = hash_stream(merged,MAX_NATIVE,checkpoint=checkpoint)
                if changed:
                    results[name] = dict(by_name[name],path=out,**evidence)
                else:
                    out.unlink()
                consumed.update(item['path'] for item in entries.values())
        yield [results.get(row['name'],row) for row in outputs], [item for item in extras if item['path'] not in consumed]


@contextmanager
def prepare_nosleep_hdr(runtime,profile,plan,outputs,originals,extras,release_dir,checkpoint):
    groups,remaining=cubes.collect(profile,plan,extras)
    with _prepare_hdr(runtime,profile,plan,outputs,originals,remaining,release_dir,checkpoint) as (base,rest):
        with cubes.prepare(groups,base,originals,release_dir,checkpoint,upload_bytes) as complete:
            yield complete,rest
