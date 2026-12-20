# SPDX-License-Identifier: GPL-3.0-only
"""Validate local, extent-bound MPEG-1 credit picture additions for MUSICUS!."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .game_patch_cinderella_compact import checked_copy
from . import musicus_ending_adjacent as adjacent
from .game_patch_tokyo_babel_mpeg import trace, trusted_tools
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_musicus_localization:windows-steam-1418180-yox-en-prepared-ending-credits', '1.6.0')
PREFIX = 'scriptneko-musicus-endings'
INTERNAL = 'base/movie/'
MAGIC = b'SNMCE1\x00\x00'
TABLE = Path(__file__).with_name('musicus_ending_ranges.json')
TABLE_PIN = '499332b658af2ee7d254adb7d0a575d502f387e999fb6c5cf6243bf63b9dfdd5'
FILES = {'ed_a.mpg', 'ed_b.mpg', 'ed_c.mpg', 'ed_d.mpg'}
BLOCK = 1024**2


def require(condition, detail, code='invalid'):
    if not condition:
        raise GameAssetError(code, detail)


def table():
    raw=TABLE.read_bytes()
    require(0<len(raw)<=128*1024 and sha256(raw).hexdigest()==TABLE_PIN,
            'MUSICUS ending credit scope changed','lineage')
    rows=json.loads(raw)
    require(set(rows)==FILES,'MUSICUS ending inventory changed','lineage')
    return rows


def selections(plan, extras, lookup):
    tagged=[row for row in extras if row['path'].partition('/')[0].casefold()==PREFIX]
    if not tagged:
        return {}
    profile=lookup()
    identity=(profile['profile_id'],profile['version'])
    require(identity in (PROFILE, adjacent.PROFILE),'Select the exact MUSICUS ending credit profile','lineage')
    choices, result=table(), {}
    captures={row['name']:row for row in plan['files'] if row['name']==row['path']}
    for row in tagged:
        parent,_,name=row['path'].partition('/')
        pair=(name==adjacent.UPLOAD and identity==adjacent.PROFILE)
        clip=adjacent.CLIP if pair else name.removesuffix('.mce')+'.mpg'
        require(parent==PREFIX and name.endswith('.mce') and clip in FILES and clip not in result,
                'Unknown or duplicate prepared MUSICUS ending')
        facts=adjacent.SLOT if pair else choices[clip]
        original=captures.get(INTERNAL+clip,{})
        require((original.get('size'),original.get('sha256'))==(facts['size'],facts['stock_sha256']),
                'Capture the exact original MUSICUS ending first','lineage')
        require(row['size']==len(MAGIC)+sum(count for _,count in facts['ranges']),
                'Prepared MUSICUS ending exceeds its exact bounded picture extents','limit')
        result[clip]=(row,facts)
    return result


def approved_new_transport(profile, item, ranges):
    if (profile['profile_id'],profile['version'])!=adjacent.PROFILE or item['name']!=item['path']:
        return False
    if not item['name'].startswith(INTERNAL):
        return False
    clip=item['name'].removeprefix(INTERNAL)
    standard=table().get(clip)
    if standard is None:
        return False
    choices=(standard,adjacent.SLOT) if clip==adjacent.CLIP else (standard,)
    before=item['original']
    return any(ranges==facts['ranges']
               and (before['size'],before['sha256'])==(facts['size'],facts['stock_sha256'])
               and item['output']['size']==facts['size'] for facts in choices)


def copy_between(source, target, count, check):
    while count:
        check()
        value=source.read(min(BLOCK,count))
        require(bool(value),'Original MUSICUS ending ended early','source_changed')
        target.write(value)
        count-=len(value)


def apply_spans(original, prepared, output, size, ranges, check):
    cursor=0
    require(prepared.read(len(MAGIC))==MAGIC,'Invalid MUSICUS credit-picture envelope')
    for offset,count in ranges:
        require(cursor<=offset<offset+count<=size,'Invalid reviewed MUSICUS ending patch extents')
        copy_between(original,output,offset-cursor,check)
        expected=original.read(count)
        edited=prepared.read(count)
        require(len(expected)==len(edited)==count,'Truncated MUSICUS prepared picture payload')
        output.write(edited)
        cursor=offset+count
    copy_between(original,output,size-cursor,check)
    require(not original.read(1) and not prepared.read(1),'Unexpected bytes after MUSICUS prepared spans')


def native_frames(decoder, path, output, check, count):
    args=('-v','error','-nostdin','-xerror','-err_detect','explode','-protocol_whitelist','file','-f','mpeg',
          '-copyts','-threads','3','-i',path,'-map','0:v:0','-an','-fps_mode','passthrough','-enc_time_base:v','demux',
          '-pix_fmt','yuv420p','-c:v','rawvideo','-threads:v','1','-f','framehash','-hash','sha256','-')
    raw=trace(decoder,args,output,check,maximum=4*BLOCK)
    require(b'#dimensions 0: 1280x720' in raw and b'#tb 0: 1/90000' in raw,
            'MUSICUS ending changed native geometry or clock')
    rows=[tuple(item.strip() for item in row.split(b',')) for row in raw.splitlines() if not row.startswith(b'#')]
    require(len(rows)==count and all(len(row)==6 and row[4]==b'1382400' and len(row[5])==64 for row in rows),
            'Unexpected MUSICUS native decoded frame count')
    return rows


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    scoped=selections(plan, extras, lambda:profile)
    if not scoped:
        yield outputs,extras
        return
    updates={}
    exports={row['name']:row for row in outputs}
    with TemporaryDirectory(dir=scratch,prefix='sn-musicus-local-endings-') as folder, trusted_tools(check) as (decoder,_):
        room=Path(folder)
        for clip,(upload,facts) in scoped.items():
            name=INTERNAL+clip
            size,checksum=facts['size'],facts['stock_sha256']
            baseline=exports.get(name,{})
            require((baseline.get('size'),baseline.get('sha256'))==(size,checksum),
                    'Prepared MUSICUS ending would overwrite a changed native output','conflict')
            first,stop=facts['window']
            at=room/clip
            at.mkdir()
            original=originals[name]
            source=at/'upload.mce'
            edited=at/'prepared.mpg'
            checked_copy(upload['source'],source,{key:upload[key] for key in ('size','sha256')},2*BLOCK,check)
            with open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as old:
                require(hash_stream(old,size,check)=={'size':size,'sha256':checksum},
                        'Captured MUSICUS ending changed','source_changed')
                old.seek(0)
                with source.open('rb') as patch, edited.open('xb') as target:
                    apply_spans(old,patch,target,size,facts['ranges'],check)
                # Every non-video program-stream byte is outside the frozen
                # physical extents. Keep the lease while checking dependencies.
                before=native_frames(decoder,original,at/'stock.frames',check,facts['pictures'])
                after=native_frames(decoder,edited,at/'prepared.frames',check,facts['pictures'])
            require([row[:-1] for row in before]==[row[:-1] for row in after]
                    and before[:first]==after[:first] and before[stop:]==after[stop:]
                    and before[first:stop]!=after[first:stop],
                    'MUSICUS credit edit changed a nonqualified frame or clock')
            with edited.open('rb') as source:
                final=hash_stream(source,size,check)
            updates[name]=dict(baseline,**final,path=edited,musicus_ending_ranges=facts['ranges'])
        used={row['path'] for row,_ in scoped.values()}
        yield [updates.get(row['name'],row) for row in outputs], [row for row in extras if row['path'] not in used]


@contextmanager
def after(previous, profile, plan, originals, scratch, check):
    with previous as (outputs, extras), prepare(profile,plan,outputs,originals,extras,scratch,check) as result:
        yield result
