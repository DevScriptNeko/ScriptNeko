# SPDX-License-Identifier: GPL-3.0-only
"""Accept exact Raging Loop AVC upload slots through local patch authoring."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from . import raging_loop_avc_native
from .game_patch_cinderella_compact import checked_copy
from .game_patch_tokyo_babel_mpeg import require, trusted_tools


PREFIX = 'scriptneko-raging-loop-captions'
TABLE = Path(__file__).with_name('raging_loop_avc_slots.json')
TABLE_PIN = '4de84327a123b55c5913848e1ea0410cdc5dd8d7ab68f85dfe2e0f61d4ff530a'
VERSION = '1.3.0'
PROFILE = 'profile_raging_loop_combined:steam-windows-648100-4422698-{}-mixed-hdr-reflection'
FIELD = 'raging_loop_avc_stock_spans'
DONOR_CAP = 8*1024**2
OUTPUT_CAP = 192*1024**2
UNQUALIFIED = 'ragingloop_data/streamingassets/movies/loop.mp4'


def catalogue():
    raw=TABLE.read_bytes()
    require(0<len(raw)<64*1024 and sha256(raw).hexdigest()==TABLE_PIN,'Raging Loop native movie scope changed','lineage')
    return json.loads(raw)['slots']


def identity(profile):
    return (profile.get('profile_id'),profile.get('version'))


def selection(plan, uploads, lookup):
    tags = [row for row in uploads if row['path'].partition('/')[0].casefold() == PREFIX]
    reserved = any(row['path'].casefold() == UNQUALIFIED for row in uploads)
    if not (tags or reserved):
        return {}
    profile = identity(lookup())
    if reserved:
        require(profile not in {(PROFILE.format('en'),VERSION),(PROFILE.format('ja'),VERSION)},
                'This Raging Loop original has no qualified prepared movie slot','conflict')
    if not tags:
        return {}
    slots = catalogue()
    frozen = {row['name']:row for row in plan['files'] if row['name']==row['path']}
    chosen = {}
    for upload in tags:
        folder,_,name = upload['path'].partition('/')
        require(folder==PREFIX and name in slots and name not in chosen,'Unknown or repeated Raging Loop AVC slot')
        slot=slots[name]
        require(profile==(PROFILE.format(slot['locale']),VERSION),'Select the exact Raging Loop locale with prepared movies','lineage')
        old=frozen.get(slot['destination'],{})
        require((old.get('sha256'),old.get('size'))==(slot['sha256'],slot['size']),
                'Capture the exact Raging Loop movie before adding its prepared group','lineage')
        require(0<upload['size']<=DONOR_CAP,'Raging Loop prepared movie exceeds the bounded upload size','limit')
        chosen[name]=(upload,slot)
    return chosen


@contextmanager
def prepare(profile,plan,outputs,originals,extras,scratch,check):
    selected=selection(plan,extras,lambda:profile)
    if not selected:
        yield outputs,extras
        return
    by_name={row['name']:row for row in outputs}
    updates={}
    with TemporaryDirectory(dir=scratch,prefix='sn-raging-loop-avc-') as directory,trusted_tools(check) as tools:
        root=Path(directory)
        for name,(upload,slot) in selected.items():
            destination=slot['destination']
            original=originals[destination]
            unchanged=by_name.get(destination,{})
            expected={key:slot[key] for key in ('size','sha256')}
            require(all(unchanged.get(key)==value for key,value in expected.items()),
                    'A prepared Raging Loop group would overwrite a changed native export','conflict')
            room=root/Path(name).stem
            room.mkdir()
            donor,changed=room/'donor.mp4',room/'prepared.mp4'
            checked_copy(upload['source'],donor,{key:upload[key] for key in ('size','sha256')},DONOR_CAP,check,code='upload_changed')
            try:
                with open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as source:
                    require(hash_stream(source,OUTPUT_CAP,checkpoint=check)==expected,
                            'Raging Loop stock movie changed before rebuild','source_changed')
                    spans=raging_loop_avc_native.verify(original,source,donor,changed,slot,tools,room,check)
            except (ValueError,KeyError,IndexError,OverflowError) as problem:
                raise GameAssetError('invalid','Raging Loop prepared AVC is outside the verified movie structure') from problem
            with changed.open('rb') as revised:
                evidence=hash_stream(revised,OUTPUT_CAP,checkpoint=check)
            updates[destination]=dict(unchanged,**evidence,path=changed,**{FIELD:spans})
        consumed={item['path'] for item,_ in selected.values()}
        yield [updates.get(row['name'],row) for row in outputs],[row for row in extras if row['path'] not in consumed]


@contextmanager
def after(previous,profile,plan,originals,scratch,check):
    with previous as (outputs,extras), prepare(profile,plan,outputs,originals,extras,scratch,check) as result:
        yield result

