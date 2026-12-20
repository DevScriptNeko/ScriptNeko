# SPDX-License-Identifier: GPL-3.0-only
"""Compose exact prepared nirvanA material DDS edits into a sealed export."""

from contextlib import contextmanager
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import GameAssetError

from .game_patch_nosleep_hdr import upload_bytes


PROFILE = ('profile_somnium2_native_assets:en-native-material-hdr-v2', '1.1.0')
PROVIDER = 'vn_unity_container'
CODEC = PROVIDER + ':somnium2-material-hdr'
NAME = ('AI_TheSomniumFiles2_Data/StreamingAssets/aa/StandaloneWindows64/'
        'item-md_r11_17_sculpture_assets_all_f54e00b2cf48b441f3792b04415be8da.bundle')
STOCK = {'size':18175750,'sha256':'8720e42dfd5fcd66327d09cfcfb15b58d606973e3b7f05722f1578e4442dd9fa'}
PREFIX = 'scriptneko-nirvana-bc6h'
DDS_SIZE = 148 + 1398128
CAP = 64 * 1024**2
KEYS = frozenset((-8010421773458470661, -6097299075690042304, -4716996676420413096,
    -2005261226542742100, -1456436058340681136, -419073211779401759, 108353889290139879,
    1093462779248954372, 1316516580004988683, 2179803398402879608, 8078084205622839392))
PATHS = {f'{PREFIX}/material-{key}.dds':key for key in KEYS}


def require(valid, message, code='invalid'):
    if not valid:
        raise GameAssetError(code, message)


def selections(plan, extras, profile_lookup):
    files = [item for item in extras if item['path'].split('/',1)[0].casefold() == PREFIX]
    if not files:
        return {}
    profile = profile_lookup()
    require((profile.get('profile_id'), profile.get('version')) == PROFILE,
            'Prepared material DDS files require the exact nirvanA HDR project', 'lineage')
    witnessed = [item for item in plan['files'] if item['name'] == item['path'] == NAME]
    require(len(witnessed) == 1 and {key:witnessed[0][key] for key in STOCK} == STOCK,
            'The exact nirvanA stock material archive is required', 'lineage')
    selected = {}
    for item in files:
        key = PATHS.get(item['path'])
        require(key is not None and key not in selected and item['size'] == DDS_SIZE,
                'Prepared nirvanA material DDS path, size or uniqueness differs')
        selected[key] = item
    return selected


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, release_dir, check):
    selected = selections(plan, extras, lambda:profile)
    if not selected:
        yield outputs, extras
        return
    found = [item for item in outputs if item['name'] == NAME]
    require(len(found) == 1 and NAME in originals, 'The nirvanA material archive was not captured', 'lineage')
    captured, = found
    require({key:captured[key] for key in STOCK} == STOCK,
            'An ordinary PNG edit already changed the same nirvanA material bundle', 'conflict')
    sources = Path(originals[NAME]), Path(captured['path'])
    incoming = {key:upload_bytes(item,check) for key,item in selected.items()}
    bind = partial(open_readonly, prevent_changes=True, writable_parents=True)
    with (TemporaryDirectory(dir=release_dir,prefix='nirvana-hdr-') as work,
          bind(sources[0].parent,sources[0].name) as stock,
          bind(sources[1].parent,sources[1].name) as base,
          runtime.plugins.operation(PROVIDER,invocation=_scope()) as plugin):
        require(hash_stream(stock, CAP, check) == STOCK and hash_stream(base, CAP, check) == STOCK,
                'The exact nirvanA material input changed after export', 'source_changed')
        codec = plugin.archive_codecs.get(CODEC)
        require(codec is not None and codec.version == '1.0.0', 'The qualified nirvanA codec is unavailable', 'lineage')
        result = Path(work)/'material.bundle'
        with result.open('x+b') as output:
            ranges = codec.merge_material_dds(stock,STOCK,output,incoming,check)
            output.seek(0)
            exact = hash_stream(output,CAP,check)
        row = {key:value for key,value in captured.items() if key not in ('copy_ranges','residual_blocks')}
        row.update(path=result,nirvana_material_copy_ranges=ranges,**exact)
        consumed = {item['path'] for item in selected.values()}
        yield [row if item is captured else item for item in outputs], [item for item in extras if item['path'] not in consumed]


@contextmanager
def after(previous, runtime, profile, plan, outputs, originals, extras, room, check):
    with previous(runtime,profile,plan,outputs,originals,extras,room,check) as (native,pending):
        with prepare(runtime,profile,plan,native,originals,pending,room,check) as result:
            yield result


def delta_matches(profile,name,path,original):
    return ((profile.get('profile_id'),profile.get('version')) == PROFILE and name == path == NAME
            and original == STOCK)

