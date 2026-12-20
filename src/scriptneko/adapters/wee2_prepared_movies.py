# SPDX-License-Identifier: GPL-3.0-only
"""Admit WEE2 opt-in films as guarded replacements for exact captured stock."""
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trusted_tools
from scriptneko.adapters.wee1_prepared_movies import decode_verify
from scriptneko.game_library.paths import open_readonly

from .wee2_mp4_contract import ENDING, ED_MAX, MIB, OPENING, PROFILE, SLOTS, UPLOAD, accepts_size, projection, require


def selections(plan, extras, identify):
    requested = [row for row in extras if row['path'].split('/',1)[0].casefold() == UPLOAD]
    if not requested:
        return {}
    require(tuple(identify())==PROFILE,'Choose the exact English WEE2 optional prepared film recipe','lineage')
    pinned = {row['name']:row for row in plan['files'] if row['name']==row['path']}
    require(all((pinned.get(name,{}).get('size'),pinned.get(name,{}).get('sha256')) == (slot.size,slot.pin)
                for name,slot in SLOTS.items()),'Exact native WEE2 movie baselines are missing','lineage')
    paths = {f'{UPLOAD}/{Path(name).name}':name for name in SLOTS}
    selected = {}
    for row in requested:
        name = paths.get(row['path'])
        require(name is not None and name not in selected,'Unknown or duplicate WEE2 prepared movie slot')
        require(accepts_size(name,row['size']),'WEE2 prepared movie extent differs','limit')
        selected[name] = row
    return selected


def normalize(name, stock_path, upload_path, upload, target, checkpoint):
    slot = SLOTS[name]
    with (open_readonly(stock_path.parent,stock_path.name,prevent_changes=True,writable_parents=True) as source,
          open_readonly(upload_path.parent,upload_path.name,prevent_changes=True,writable_parents=True) as prepared):
        stock = memoryview(source.read(slot.size+1))
        edition = memoryview(prepared.read((slot.size if name==OPENING else ED_MAX)+1))
        require(len(edition)==upload['size'] and sha256(edition).hexdigest()==upload['sha256'],
                'The WEE2 upload changed after staging','upload_changed')
        accepted = projection(name,stock,edition,checkpoint)
        boundary = accepted.padding_start
        blocks = (edition,) if boundary is None else (edition[:boundary],stock[boundary:])
        verified = sha256()
        with target.open('xb') as output:
            for section in blocks:
                for start in range(0,len(section),MIB):
                    checkpoint()
                    data = section[start:start+MIB]
                    output.write(data)
                    verified.update(data)
        return verified.hexdigest(),accepted.changed_windows


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, checkpoint):
    chosen = selections(plan,extras,lambda:(profile['profile_id'],profile['version']))
    if not chosen:
        yield outputs,extras
        return
    by_name = {row['name']:row for row in outputs}
    updated = {}
    with TemporaryDirectory(dir=scratch,prefix='sn-wee2-prepared-') as local, trusted_tools(checkpoint) as (decoder,_):
        for index,(name,upload) in enumerate(chosen.items()):
            slot = SLOTS[name]
            baseline = by_name.get(name,{})
            require((baseline.get('size'),baseline.get('sha256'))==(slot.size,slot.pin),
                    'Prepared WEE2 would overwrite an independent native export','conflict')
            stock_path, upload_path = map(Path,(originals[name],upload['source']))
            room = Path(local)/str(index)
            room.mkdir()
            target = room/'localized.mp4'
            checksum, windows = normalize(name,stock_path,upload_path,upload,target,checkpoint)
            # Keep both original and normalized handles stable throughout trusted external decoding.
            with (open_readonly(stock_path.parent,stock_path.name,prevent_changes=True,writable_parents=True),
                  open_readonly(target.parent,target.name,prevent_changes=True,writable_parents=True)):
                decode_verify(decoder,stock_path,target,room,replace(slot,windows=windows),checkpoint)
            updated[name] = baseline | {'path':target,'size':target.stat().st_size,'sha256':checksum}
        consumed = {row['path'] for row in chosen.values()}
        yield [updated.get(row['name'],row) for row in outputs], [row for row in extras if row['path'] not in consumed]


@contextmanager
def after_wee1(profile, previous, runtime, plan, outputs, originals, extras, scratch, checkpoint):
    with previous(runtime,plan,outputs,originals,extras,scratch,checkpoint) as (prior,pending):
        with prepare(profile,plan,prior,originals,pending,scratch,checkpoint) as combined:
            yield combined
