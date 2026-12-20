# SPDX-License-Identifier: GPL-3.0-only
"""Admit only bounded caption IVF groups for the two exact LOOPERS EN openings."""

from contextlib import contextmanager
from gzip import GzipFile
from hashlib import sha256
import json
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory

from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches import delta, fpac_stock_delta
from scriptneko.game_patches.reader import hash_stream

from . import loopers_opening_vp9_later as later
from .game_patch_cinderella_compact import checked_copy
from .game_patch_tokyo_babel_mpeg import trusted_tools
from .trails_vp9_media import MAX_MOVIE, approved_gop, require
from . import trails_vp9_splice as splice, trails_vp9_transport as transport

PROFILE = ('profile_loopers:windows-1811500-en-loose-openings-v5', '1.4.0')
BASE = ('profile_loopers:windows-1811500-en-atlases-prepared-mvt-v4', '1.3.0')
DIRECTORY = 'files/movie'
PREFIX = 'scriptneko-loopers-opening'
MAX_DONOR = 4 * 1024**2
SLOTS = {'opening-1':f'{DIRECTORY}/1stOP.webm', 'opening-2':f'{DIRECTORY}/2ndOP.webm'}
_RESERVED = frozenset(path.casefold() for path in (*SLOTS.values(), *(f'{DIRECTORY}/low/{Path(name).name}' for name in SLOTS.values())))
CATALOGUE = Path(__file__).with_name('loopers_opening_vp9_catalogue.json')


def catalogue():
    return json.loads(CATALOGUE.read_bytes())['slots']


def matching(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE or later.profile_is_later(profile)


def slots_for(profile):
    base=catalogue()
    return base | later.catalogue() if later.profile_is_later(profile) else base


def selections(plan, uploads, profile_lookup):
    declarations = [row for row in uploads if row['path'].partition('/')[0].casefold() == PREFIX]
    reserved = any(row['path'].casefold() in _RESERVED for row in uploads)
    if not declarations and not reserved:
        return {}
    profile = profile_lookup()
    enabled = matching(profile)
    require(not (reserved and enabled), 'The audited full and low LOOPERS openings are reserved for native patching', 'conflict')
    if not declarations:
        return {}
    require(enabled, 'Choose the optional LOOPERS English opening captions recipe', 'lineage')
    captured = {row['name']:row for row in plan['files'] if row['name'] == row['path']}
    slots = slots_for(profile)
    output = {}
    for upload in declarations:
        group, _, filename = upload['path'].partition('/')
        label = filename.removesuffix('.ivf')
        qualified = slots.get(label)
        name = qualified['name'] if qualified else None
        require(group == PREFIX and filename == label + '.ivf' and name is not None and label not in output,
                'Choose a distinct qualified LOOPERS opening caption', 'conflict')
        stock = captured.get(name, {})
        require((stock.get('size'), stock.get('sha256')) == (qualified['stock_size'], qualified['stock_sha256']),
                'Capture the exact stock LOOPERS opening', 'lineage')
        require(32 < upload['size'] <= qualified.get('max_donor_bytes',MAX_DONOR), 'Prepared LOOPERS caption exceeds its byte limit', 'limit')
        output[label] = upload
    return output


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan, extras, lambda:profile)
    if not chosen:
        yield outputs, extras
        return
    slots = slots_for(profile)
    baseline = {row['name']:row for row in outputs}
    amended = {}
    with TemporaryDirectory(dir=scratch, prefix='sn-loopers-vp9-prepared-') as folder, trusted_tools(check) as (decoder,_):
        media = {}
        for label, upload in chosen.items():
            media.setdefault(slots[label]['name'],{})[label]=upload
        for name, group in media.items():
            first=slots[next(iter(group))]
            row=baseline.get(name,{})
            exact={'size':first['stock_size'],'sha256':first['stock_sha256']}
            require(all(row.get(key)==value for key,value in exact.items()),
                    'Prepared caption conflicts with another LOOPERS native export','conflict')
            stock_path=Path(originals[name])
            with open_readonly(stock_path.parent,stock_path.name,prevent_changes=True,writable_parents=True) as stock:
                require(hash_stream(stock,exact['size'],check)==exact,'Captured LOOPERS opening changed','source_changed')
                stock.seek(0)
                raw=stock.read(exact['size'])
            selected,flags=[],[]
            for label,upload in group.items():
                record=slots[label]
                room=Path(folder)/label
                room.mkdir()
                donor=room/'prepared.ivf'
                checked_copy(upload['source'],donor,{key:upload[key] for key in ('size','sha256')},
                             record.get('max_donor_bytes',MAX_DONOR),check)
                if 'stock_reference_prefix' in record:
                    edits,flag=later.approved_tail(decoder,raw,donor,record,room,check)
                    flags.append(flag)
                else:
                    edits=approved_gop(decoder,raw,donor,record,room,check)
                selected.extend(zip(record['packets'],edits,strict=True))
            selected.sort(key=lambda pair:int(pair[0]['pos']))
            records,donors=zip(*selected,strict=True)
            require(len({int(record['pos']) for record in records})==len(records),
                    'Prepared LOOPERS caption selections overlap','conflict')
            movie=Path(folder)/Path(name).name
            try:
                with movie.open('xb') as destination:
                    later.canonical_stock_edit(raw,records,donors,flags,destination)
            except (ValueError, KeyError, OverflowError):
                require(False,'Prepared LOOPERS caption could not preserve stock indexes')
            bound=sum(slots[label].get('max_donor_bytes',MAX_DONOR) for label in group)
            with movie.open('rb') as result:
                verified=hash_stream(result,exact['size']+bound,check)
            amended[name]={**row,**verified,'path':movie}
        consumed = {row['path'] for row in chosen.values()}
        yield [amended.get(row['name'],row) for row in outputs], [row for row in extras if row['path'] not in consumed]


def delta_applies(profile, name, path):
    return matching(profile) and name == path and name in SLOTS.values()


def write_delta(original,target,destination,*,name,original_size,output_size,checkpoint,profile=None):
    label, = [label for label,path in SLOTS.items() if name==path]
    record = catalogue()[label]
    possible_late=later.catalogue() if later.profile_is_later(profile) and name==later.SECOND else {}
    upper=MAX_DONOR+sum(slot['max_donor_bytes'] for slot in possible_late.values())
    require(2*delta.BLOCK <= min(original_size,output_size) <= max(original_size,output_size) <= MAX_MOVIE
            and original_size == record['stock_size'] and output_size <= original_size+upper,
            'LOOPERS delta exceeds its qualified extents','limit')
    original.seek(0)
    target.seek(0)
    before = original.read(original_size+1)
    after = target.read(output_size+1)
    original_pin = sha256(before).hexdigest()
    require(len(before)==original_size and original_pin==record['stock_sha256'] and len(after)==output_size,
            'LOOPERS exact stock or output does not match its original extent','source_changed')
    admitted_late=False
    if possible_late:
        choices={label:record}|possible_late
        try:
            chosen=later.verified_output_slots(before,after,choices,checkpoint)
        except (KeyError,OverflowError,ValueError) as error:
            if getattr(error,'code',None):
                raise
            require(False,'LOOPERS caption does not match an exact stock rebuild','conflict')
        admitted_late=bool(chosen & possible_late.keys())
        remaining_bound=sum(choices[key].get('max_donor_bytes',MAX_DONOR) for key in chosen)
        require(output_size<=original_size+remaining_bound,
                'The selected LOOPERS caption windows exceed their combined size budget','limit')
    spans = transport.alignment(before,after)
    del before, after
    stops = [span[1] for span in spans]
    require(all(0<=lo<hi<=output_size and 0<=lo+move<hi+move<=original_size for lo,hi,move in spans),
            'LOOPERS alignment escapes a captured extent')
    target.seek(0)
    following = sha256()
    position = copied = xored = 0
    with GzipFile(fileobj=destination,mode='wb',compresslevel=6,mtime=0,filename='') as compact:
        compact.write(delta.MAGIC+pack('<QQ',original_size,output_size))
        while position<output_size:
            checkpoint()
            remaining=output_size-position
            width=delta.BLOCK if remaining>=2*delta.BLOCK else remaining
            anchor=fpac_stock_delta.old_position(spans,stops,position,width,original_size)
            original.seek(anchor)
            left,right=original.read(width),target.read(width)
            require(len(left)==len(right)==width,'A verified LOOPERS byte range changed','source_changed')
            following.update(right)
            if left==right and width==delta.BLOCK:
                compact.write(b'C'+pack('<QI',anchor,width))
                copied+=width
            else:
                compact.write(b'X'+pack('<QI',anchor,width))
                compact.write(delta._xor(left,right))
                xored+=width
            position+=width
        compact.write(b'E')
    require(copied+xored==output_size and (copied*2>output_size if admitted_late else copied*5>output_size*4),
            'LOOPERS caption no longer reuses the qualified stock majority')
    return dict(original_sha256=original_pin,output_sha256=following.hexdigest(),
                stock_copy_bytes=copied,stock_xor_bytes=xored,literal_bytes=0)
