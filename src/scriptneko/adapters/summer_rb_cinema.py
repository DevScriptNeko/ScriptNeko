# SPDX-License-Identifier: GPL-3.0-only
"""Admit only exact, locally prepared English Summer Pockets VP9 caption intervals."""

from contextlib import contextmanager
from functools import lru_cache
from hashlib import sha256
import json
from mmap import ACCESS_READ, mmap
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .game_patch_tokyo_babel_mpeg import trusted_tools
from .summer_rb_cinema_splice import replace
from .trails_vp9_media import MAX_DONOR, approved_gop


PROFILE = ('profile_summer_pockets_rb_cinema:steam-english-prepared-credits-22108909','1.10.0')
FOLDER = 'scriptneko-summer-rb-credits'
TABLE = 'summer_rb_cinema_slots.json'
TABLE_SHA = '914e2c67b4456fb4953089697cb0edfa586f7f5d87c9a2266f451eee5bd2b5d5'
REGIONAL_PROFILE = ('profile_summer_pockets_rb_cinema:steam-regional-prepared-credits-22108909', '1.11.0')
REGIONAL_TABLE = 'summer_rb_regional_slots.json'
REGIONAL_TABLE_SHA = '4c3f1e79084cfa8cdb892ea145d1773608a4bed3958809dda5cafc45ed9cc699'


def require(condition, detail, code='invalid'):
    if not condition:
        raise GameAssetError(code,detail)


@lru_cache(maxsize=1)
def catalogue():
    raw = Path(__file__).with_name(TABLE).read_bytes()
    require(sha256(raw).hexdigest()==TABLE_SHA,'The approved Summer Pockets cinema table differs')
    return json.loads(raw)['slots']


@lru_cache(maxsize=1)
def regional_catalogue():
    raw = Path(__file__).with_name(REGIONAL_TABLE).read_bytes()
    require(sha256(raw).hexdigest()==REGIONAL_TABLE_SHA,'The regional Summer Pockets cinema table differs')
    document = json.loads(raw)
    require(document['schema_version']==1,'Unsupported regional Summer Pockets cinema table')
    return document['slots']


def catalogue_for(profile):
    identity = profile.get('profile_id'),profile.get('version')
    if identity==PROFILE:
        return catalogue()
    if identity==REGIONAL_PROFILE:
        return regional_catalogue()
    return {}


def matches(profile):
    return (profile.get('profile_id'),profile.get('version')) in (PROFILE, REGIONAL_PROFILE)


def slot_for(destination):
    for slots in (catalogue(), regional_catalogue()):
        for slot in slots.values():
            if slot['destination']==destination:
                return slot
    return None


def select(plan, extras, profile_lookup):
    prepared = [row for row in extras if row['path'].partition('/')[0].casefold()==FOLDER]
    if not prepared:
        return {}
    profile = profile_lookup()
    require(matches(profile),'Choose the exact optional Summer Pockets credits recipe for this slot','lineage')
    slots = catalogue_for(profile)
    captured = {row['name']:row for row in plan['files'] if row['path']==row['name']}
    chosen = {}
    for row in prepared:
        folder, _, name = row['path'].partition('/')
        purpose = name.removesuffix('.ivf')
        require(folder==FOLDER and name==purpose+'.ivf' and purpose in slots and purpose not in chosen,
                'Choose one distinct prepared Summer Pockets slot')
        slot = slots[purpose]
        destination = slot['destination']
        carrier = captured.get(destination,{})
        require((carrier.get('size'),carrier.get('sha256'))==(slot['stock_bytes'],slot['stock_sha256'])
                and any(source['name']==destination
                        and source.get('archive',{}).get('codec_id')=='resource_loose_raster:single-file'
                        for source in profile['sources']),
                'Capture the exact original Summer Pockets movie with its matching prepared slot','lineage')
        require(44<row['size']<=MAX_DONOR,'The prepared Summer Pockets VP9 group exceeds its limit','limit')
        chosen[purpose] = row
    return chosen


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    chosen = select(plan,extras,lambda: profile)
    if not chosen:
        yield outputs,extras
        return
    baseline = {row['name']:row for row in outputs}
    updates = {}
    with TemporaryDirectory(dir=scratch,prefix='sn-summer-rb-cinema-') as path, trusted_tools(check) as (decoder,_):
        for label,upload in chosen.items():
            slot = catalogue_for(profile)[label]
            destination = slot['destination']
            expected = dict(size=slot['stock_bytes'],sha256=slot['stock_sha256'])
            captured = baseline.get(destination,{})
            require(all(captured.get(key)==value for key,value in expected.items()),
                    'Prepared credit overlaps another edit of the same native movie','conflict')
            original = Path(originals[destination])
            room = Path(path)/label
            room.mkdir()
            donor = room/'donor.ivf'
            checked_copy(upload['source'],donor,{key:upload[key] for key in ('sha256','size')},MAX_DONOR,check,
                         code='upload_changed')
            output = room/'rebuilt.webm'
            alignment = []
            try:
                with open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as leased:
                    require(hash_stream(leased,expected['size'],check)==expected,
                            'The original Summer Pockets movie differs from the approved build','source_changed')
                    with mmap(leased.fileno(),0,access=ACCESS_READ) as stock:
                        parts = approved_gop(decoder,stock,donor,slot,room,check)
                        with output.open('xb') as revised:
                            replace(stock,slot['packets'],parts,revised,alignment=alignment)
            except (ValueError,IndexError,KeyError,OverflowError) as error:
                raise GameAssetError('invalid','The prepared Summer Pockets VP9 interval differs from the exact slot') from error
            with output.open('rb') as revised:
                proof = hash_stream(revised,expected['size']+MAX_DONOR,check)
            ranges = tuple((begin+shift,begin,end-begin) for begin,end,shift in alignment)
            require(bool(ranges),'The revised movie has no proved copy spans')
            updates[destination] = {**captured,**proof,'path':output,'summer_rb_stock_ranges':ranges}
            for temporary in (donor,room/'stock-verify.ivf'):
                temporary.unlink()
        consumed = {row['path'] for row in chosen.values()}
        yield [updates.get(row['name'],row) for row in outputs],[row for row in extras if row['path'] not in consumed]


@contextmanager
def after(previous, profile, plan, originals, scratch, check):
    with previous as (outputs,extras):
        with prepare(profile,plan,outputs,originals,extras,scratch,check) as result:
            yield result
