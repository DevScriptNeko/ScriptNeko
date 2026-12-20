# SPDX-License-Identifier: GPL-3.0-only
"""Route staged WEE1 title/credits movies to their authenticated stock baselines."""
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trace, trusted_tools
from scriptneko.game_library.paths import open_readonly

from .wee1_mp4_contract import MIB, PROFILE, SLOTS, UPLOAD, projection, require


def selections(plan, extras, identify):
    chosen = {}
    requested = [row for row in extras if row['path'].split('/',1)[0].casefold() == UPLOAD]
    if not requested:
        return chosen
    require(tuple(identify()) == PROFILE,'Choose the exact English WEE1 optional prepared film recipe','lineage')
    pinned = {row['name']:row for row in plan['files'] if row['name']==row['path']}
    require(all((pinned.get(name,{}).get('size'),pinned.get(name,{}).get('sha256')) == (slot.size,slot.pin)
                for name,slot in SLOTS.items()),'Exact native WEE1 movie baselines are missing','lineage')
    paths={f'{UPLOAD}/{Path(name).name}':name for name in SLOTS}
    for row in requested:
        name=paths.get(row['path'])
        require(name is not None and name not in chosen,'Unknown or duplicate WEE1 prepared movie slot')
        require(type(row['size']) is int and row['size']==SLOTS[name].size,'WEE1 prepared movie extent differs','limit')
        chosen[name]=row
    return chosen


def frames(decoder, path, log, slot, checkpoint):
    args=('-nostdin','-v','error','-err_detect','explode','-xerror','-protocol_whitelist','file','-f','mov',
          '-threads','2','-copyts','-i',path,'-map','0:v:0','-an','-fps_mode','passthrough',
          '-enc_time_base:v','demux','-threads:v','1','-pix_fmt','yuv420p','-c:v','rawvideo',
          '-f','framehash','-hash','sha256','-')
    raw=trace(decoder,args,log,checkpoint,maximum=2*MIB)
    require(f'#dimensions 0: {slot.width}x{slot.height}'.encode() in raw
            and f'#tb 0: {slot.clock}'.encode() in raw,'WEE1 native frame dimensions or clock differ')
    rows=[tuple(cell.strip() for cell in line.split(b',')) for line in raw.splitlines() if not line.startswith(b'#')]
    require(len(rows)==slot.pictures and all(len(row)==6 and row[0]==b'0' and len(row[-1])==64 for row in rows),
            'WEE1 decoded picture count differs')
    return rows


def decode_verify(decoder, stock, target, folder, slot, checkpoint):
    left=frames(decoder,stock,folder/'stock.frames',slot,checkpoint)
    right=frames(decoder,target,folder/'local.frames',slot,checkpoint)
    covered={n for start,stop in slot.windows for n in range(start,stop)}
    require([row[:3]+row[4:5] for row in left]==[row[:3]+row[4:5] for row in right]
            and Counter(row[3] for row in left)==Counter(row[3] for row in right),
            'WEE1 edited film changed its decoded timing')
    require(all(left[i]==right[i] for i in range(len(left)) if i not in covered)
            and any(left[i][-1]!=right[i][-1] for i in covered),
            'WEE1 edit escaped the selected pictures or contains no decoded change')


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, checkpoint):
    selected=selections(plan,extras,lambda:(profile['profile_id'],profile['version']))
    if not selected:
        yield outputs,extras
        return
    defaults={row['name']:row for row in outputs}
    updated={}
    with TemporaryDirectory(dir=scratch,prefix='sn-wee1-prepared-') as local, trusted_tools(checkpoint) as (decoder,_):
        for index,(name,upload) in enumerate(selected.items()):
            slot=SLOTS[name]
            baseline=defaults.get(name,{})
            require((baseline.get('size'),baseline.get('sha256'))==(slot.size,slot.pin),
                    'Prepared WEE1 would overwrite an independent native export','conflict')
            stock_path, upload_path = map(Path,(originals[name],upload['source']))
            room=Path(local)/str(index)
            room.mkdir()
            target=room/'localized.mp4'
            with (open_readonly(stock_path.parent,stock_path.name,prevent_changes=True,writable_parents=True) as source,
                  open_readonly(upload_path.parent,upload_path.name,prevent_changes=True,writable_parents=True) as prepared):
                stock=memoryview(source.read(slot.size+1))
                edition=memoryview(prepared.read(slot.size+1))
                require(sha256(edition).hexdigest()==upload['sha256'],'The WEE1 upload changed after staging','upload_changed')
                accepted=projection(stock,edition,slot,checkpoint)
                offset=accepted.padding_start
                # A conventional zero-filled free box would carry stock bytes in XOR residuals.
                # Populate its inert payload with identical-position original bytes via stock copies.
                segments=(edition[:offset],stock[offset:])
                verified=sha256()
                with target.open('xb') as output:
                    for section in segments:
                        for start in range(0,len(section),MIB):
                            checkpoint()
                            part=section[start:start+MIB]
                            output.write(part)
                            verified.update(part)
                del stock,edition,segments
                decode_verify(decoder,stock_path,target,room,slot,checkpoint)
            updated[name]=baseline | {'path':target,'size':slot.size,'sha256':verified.hexdigest()}
        consumed={row['path'] for row in selected.values()}
        yield [updated.get(row['name'],row) for row in outputs], [row for row in extras if row['path'] not in consumed]


@contextmanager
def after_until(profile, previous, runtime, plan, outputs, originals, extras, scratch, checkpoint):
    with previous(runtime,plan,outputs,originals,extras,scratch,checkpoint) as (prior,pending):
        with prepare(profile,plan,prior,originals,pending,scratch,checkpoint) as combined:
            yield combined
