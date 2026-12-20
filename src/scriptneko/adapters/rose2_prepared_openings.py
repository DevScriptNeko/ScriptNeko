# SPDX-License-Identifier: GPL-3.0-only
"""Bind local prepared Baseline AVC clips to two exact Rose Guns Days 2 carriers."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from . import raging_loop_avc_native
from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.delta_shifted_xor import encode as stock_relative
from scriptneko.game_patches.errors import PatchError
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import require, trusted_tools
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_rose_guns_days_s2_shared_script:steam-4514210-en-prepared-baseline-openings','1.7.0')
MISSION_PROFILE = ('profile_rose_guns_days_s2_shared_script:steam-4514210-en-missions-and-prepared-openings', '1.8.0')
MISSION_PATH = 'RGD/script/compiled/_mission.nsp'
MISSION_STOCK = '5d4711354d814578345638601e7410f6af342d74699f72327930213e40241527'
MISSION_BYTES = 185143
MISSION_MAX = 8*1024**2
QUALIFIED_PROFILES = frozenset((PROFILE,MISSION_PROFILE))
PREFIX = 'scriptneko-rose2-openings'
FIELD = 'rose2_baseline_stock_spans'
DONOR_LIMIT = 4*1024**2
OUTPUT_LIMIT = 48*1024**2
SLOTS = {
    'op1.mp4':{'destination':'RGD/movie/rgd_op1.mp4','size':33639062,
               'sha256':'9b8b799fa483ed4e21b458c7e74cb26c6f4e3075730cba6f331588eeda358fed',
               'window':(418,451),'pictures':3282,'aac':4718,'parameter_id':1,'width':640},
    'op2.mp4':{'destination':'RGD/movie/rgd_op2.mp4','size':27422158,
               'sha256':'9ed88941fae51b06d504a1b29bf92f462291482900ca1e21978932311022f29d',
               'window':(1088,1121),'pictures':3022,'aac':4344,'parameter_id':1,'width':636},
}


def selection(profile_lookup, plan, uploads):
    raw_names = {row['destination'].casefold() for row in SLOTS.values()}
    prepared = [item for item in uploads if item['path'].partition('/')[0].casefold()==PREFIX]
    raw = any(item['path'].casefold() in raw_names for item in uploads)
    if not prepared and not raw:
        return {}
    profile = profile_lookup()
    is_qualified = (profile.get('profile_id'),profile.get('version')) in QUALIFIED_PROFILES
    require(not (raw and is_qualified),'Use the prepared Rose Guns Days opening slot','conflict')
    if not prepared:
        return {}
    require(is_qualified,'Select the exact Rose Guns Days prepared-opening preset','lineage')
    captured = {item['name']:item for item in plan['files'] if item['name']==item['path']}
    selected = {}
    for item in prepared:
        folder,_,name = item['path'].partition('/')
        require(folder==PREFIX and name in SLOTS and name not in selected,'Unknown or repeated Rose 2 opening')
        slot = SLOTS[name]
        source = captured.get(slot['destination'],{})
        require((source.get('sha256'),source.get('size'))==(slot['sha256'],slot['size']),
                'Capture the matching original Rose 2 movie first','lineage')
        require(0<item['size']<=DONOR_LIMIT,'Rose 2 prepared clip exceeds its size limit','limit')
        selected[name] = item,slot
    return selected


@contextmanager
def prepared(profile,plan,outputs,originals,extras,scratch,check):
    selected = selection(lambda:profile,plan,extras)
    if not selected:
        yield outputs,extras
        return
    current = {item['name']:item for item in outputs}
    updates = {}
    with TemporaryDirectory(dir=scratch,prefix='sn-rose2-prepared-openings-') as local, trusted_tools(check) as tools:
        room = Path(local)
        for name,(upload,slot) in selected.items():
            destination = slot['destination']
            unchanged = current.get(destination,{})
            expected = {key:slot[key] for key in ('size','sha256')}
            require(all(unchanged.get(key)==value for key,value in expected.items()),
                    'A prepared Rose 2 clip would replace another edit','conflict')
            workspace = room/Path(name).stem
            workspace.mkdir()
            original = originals[destination]
            donor,target = workspace/'donor.mp4',workspace/'target.mp4'
            checked_copy(upload['source'],donor,{key:upload[key] for key in ('size','sha256')},DONOR_LIMIT,check,
                         code='upload_changed')
            try:
                with open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as source:
                    require(hash_stream(source,OUTPUT_LIMIT,check)==expected,'Rose 2 original movie changed','source_changed')
                    spans = raging_loop_avc_native.verify(original,source,donor,target,slot,tools,workspace,check,
                                          baseline_shape=(slot['width'],360,'1/90000','yuv420p'))
            except (KeyError,ValueError,OverflowError,IndexError) as error:
                raise GameAssetError('invalid','Prepared Rose 2 movie failed its exact Baseline format checks') from error
            with target.open('rb') as file:
                updated = hash_stream(file,OUTPUT_LIMIT,check)
            updates[destination] = dict(unchanged,**updated,path=target,**{FIELD:spans})
        consumed = {item['path'] for item,_ in selected.values()}
        yield [updates.get(item['name'],item) for item in outputs],[item for item in extras if item['path'] not in consumed]


@contextmanager
def after(previous, profile, plan, originals, scratch, check):
    with previous as (outputs, extras):
        with prepared(profile, plan, outputs, originals, extras, scratch, check) as updated:
            yield updated

REVIEWED_ORDINARY_PATHS = frozenset(('RGD/script/compiled/session2_1.nsp', 'RGD/hibmp/system/logo.png'))


def transport_matches(profile, item):
    identity = (profile.get('profile_id'),profile.get('version'))
    if identity == MISSION_PROFILE and item['name'].casefold() == MISSION_PATH.casefold():
        if item['name'] != MISSION_PATH or item['path'] != MISSION_PATH:
            raise PatchError('invalid_outputs')
        if item['original'] != {'size':MISSION_BYTES,'sha256':MISSION_STOCK}:
            raise PatchError('source_changed')
        if not MISSION_BYTES < item['output']['size'] <= MISSION_MAX:
            raise PatchError('invalid_outputs')
        return True
    if identity not in QUALIFIED_PROFILES or item['name'] != item['path']:
        return False
    if any(item['name'] == row['destination'] for row in SLOTS.values()):
        return True
    if item['name'] in REVIEWED_ORDINARY_PATHS:
        source, output = item['original']['size'], item['output']['size']
        return output >= BLOCK and source >= min(output, 2 * BLOCK - 1)
    return False


def write(item, original, target, wire, spans, checkpoint):
    source_size, output_size = item['original']['size'], item['output']['size']
    if item['name'] in REVIEWED_ORDINARY_PATHS or item['name'] == MISSION_PATH:
        width = min(BLOCK, source_size, output_size)
        original.seek(0)
        target.seek(0)
        stock, edited = original.read(width), target.read(width)
        if len(stock) != width or len(edited) != width:
            raise PatchError('output_changed')
        prefix = next((index for index, pair in enumerate(zip(stock, edited, strict=True)) if pair[0] != pair[1]), width)
        if prefix < 4:
            raise PatchError('output_changed')
        spans = ((0, 0, prefix),)
    if not spans:
        raise PatchError('invalid_outputs')
    result = stock_relative(original, target, wire, source_size, output_size, spans, checkpoint)
    if item['name'] == MISSION_PATH and (result['original_sha256'] != MISSION_STOCK
            or result['output_sha256'] != item['output']['sha256'] or result['literal_bytes']):
        raise PatchError('output_changed')
    return result
