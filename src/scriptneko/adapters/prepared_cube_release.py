# SPDX-License-Identifier: GPL-3.0-only
"""Compose approved OXENFREE DDS Cubemaps after normal dialogue and image export."""

from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_if_found_hdr import bind, digest, require
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_patches.reader import hash_stream

from .cube_patch import HEADER, LIMIT, PIXELS, compose_pair
from .prepared_oxenfree_splash_release import prepare as prepare_splash


PROFILE = ('profile_oxenfree:windows-388880-desktop-locales-v5','1.5.0')
PREFIX = 'scriptneko-oxenfree-hdr'
NATIVE_ROOT = 'OXENFREE_Data/'
CATALOG = json.loads(Path(__file__).with_name('oxenfree_prepared_cube_catalogue.json').read_bytes())
PATHS = {f'{PREFIX}/{Path(name).stem}.dds': name for name in CATALOG}
UNITY = 'vn_unity_container'


def selections(plan, extras):
    candidates = [row for row in extras if row['path'].split('/',1)[0].casefold() == PREFIX]
    if not candidates:
        return {}
    by_path = {row['path']: row for row in candidates}
    require(len(by_path) == len(candidates) and by_path.keys() <= PATHS.keys(),
            'Choose a distinct reviewed OXENFREE Cubemap path', 'conflict')
    pins = {row['name']:row['sha256'] for row in plan['files'] if row['name'] == row['path']}
    selected = {}
    for path,row in by_path.items():
        filename = PATHS[path]
        asset,stream = NATIVE_ROOT + filename,NATIVE_ROOT + filename + '.resS'
        witness = CATALOG[filename]
        require(pins.get(asset) == witness['asset_sha256'] and pins.get(stream) == witness['sidecar_sha256'],
                'The selected Cubemap requires the exact captured Steam assets and sidecar', 'lineage')
        require(row['size'] == HEADER + PIXELS[witness['dxgi']][0],
                'The prepared Cubemap differs from the native DDS extent')
        selected[filename] = row
    return selected


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    selection = selections(plan,extras)
    if not selection:
        yield outputs,extras
        return
    require((profile['profile_id'],profile['version']) in (PROFILE,('profile_oxenfree:windows-388880-desktop-locales-v6', '1.6.0'), ('profile_oxenfree:windows-388880-desktop-locales-v7-splash', '1.7.0')),
            'The prepared Cubemap requires the qualified OXENFREE project recipe','lineage')
    exported = {row['name']:row for row in outputs}
    updated = {}
    with (TemporaryDirectory(dir=scratch,prefix='oxenfree-prepared-cubes-') as directory,
          runtime.plugins.operation(UNITY,invocation=_scope()) as plugin):
        codec = plugin.archive_codecs[UNITY+':serialized']
        require(codec.version == '1.0.0','The reviewed native Unity codec is unavailable','lineage')
        for filename,item in selection.items():
            route = CATALOG[filename]
            asset,stream = NATIVE_ROOT + filename,NATIVE_ROOT + filename + '.resS'
            require(all(name in originals and name in exported for name in (asset,stream)),
                    'Export both native Cubemap carrier files before building the patch','lineage')
            pair = {name: exported[name] for name in (asset,stream)}
            local = Path(directory) / filename
            local.mkdir()
            paths = [local/Path(name).name for name in pair]
            with ExitStack() as stack:
                upload = bind(stack,item['source'])
                digest(upload,item,HEADER+PIXELS[route['dxgi']][0],check)
                handles = [bind(stack,row['path']) for row in pair.values()]
                for handle,row in zip(handles,pair.values(),strict=True):
                    digest(handle,row,LIMIT,check)
                compose_pair(codec,*handles,*paths,route,upload.read(),check)
            for name,path in zip(pair,paths,strict=True):
                with path.open('rb') as result:
                    updated[name] = dict(pair[name],path=path,**hash_stream(result,LIMIT,checkpoint=check))
        yield [updated.get(row['name'],row) for row in outputs],[row for row in extras if row['path'] not in PATHS]


@contextmanager
def after_everlasting(previous, runtime, profile, plan, outputs, originals, extras, scratch, check):
    with previous(profile,plan,outputs,originals,extras,scratch,check) as (native,remaining):
        with prepare(runtime,profile,plan,native,originals,remaining,scratch,check) as (cube_outputs,cube_extras):
            with prepare_splash(runtime,profile,plan,cube_outputs,originals,cube_extras,scratch,check) as result:
                yield result
