# SPDX-License-Identifier: GPL-3.0-only
"""Prepare exact native Spirit Hunter: NG credit windows on captured stock files."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_tokyo_babel_mpeg import checked_copy, trace, trusted_tools
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_spirit_hunter_ng:windows-1100430-bra-and-stock-credit-slots','1.3.0')
PREFIX = 'scriptneko-spirit-hunter-ng'
CATALOG = Path(__file__).with_name('spirit_hunter_ng_credit_slots.json')
CREDIT_FILMS = ('ed.mp4','ed_JP.mp4')
BLOCK = 1024**2


def require(condition, message, code='invalid'):
    if not condition:
        raise GameAssetError(code,message)


def catalog():
    return json.loads(CATALOG.read_bytes())['movies']


def selections(plan, extras):
    chosen = {}
    stock = catalog()
    captures = {row['name']:row for row in plan['files'] if row['name']==row['path']}
    for upload in extras:
        directory, _, name = upload['path'].partition('/')
        if directory.casefold()!=PREFIX:
            continue
        require(directory==PREFIX and name in CREDIT_FILMS and name not in chosen,
                'Choose a single exact path per prepared Spirit Hunter credit film')
        record, captured = stock[name], captures.get(name,{})
        require((captured.get('size'),captured.get('sha256'))==(record['size'],record['stock_sha256']),
                'Capture the exact original Spirit Hunter credit film first','lineage')
        require(upload['size']==record['size'],'Prepared credit film must retain its original file size','limit')
        chosen[name] = upload
    return chosen


def compare_carriers(stock, edited, record, check):
    with open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True) as original, edited.open('rb') as later:
        source = hash_stream(original,record['size'],check)
        require(source=={'size':record['size'],'sha256':record['stock_sha256']},
                'Captured Spirit Hunter credit film changed','source_changed')
        original.seek(0)
        found, cursor = [], 0
        for group in record['groups']:
            changed_count = 0
            for start,length in group['ranges']:
                require(cursor<=start<start+length<=record['size'],'Invalid qualified credit sample extent')
                compare_unedited(original,later,start-cursor,check)
                before,after = original.read(length),later.read(length)
                require(len(before)==len(after)==length,'Prepared credit sample is truncated')
                changed_count += before!=after
                cursor = start+length
            require(changed_count in {0,len(group['ranges'])},'Replace a whole qualified Spirit Hunter credit group')
            if changed_count:
                found.extend(range(group['first'],group['end']))
        compare_unedited(original,later,record['size']-cursor,check)
        require(not original.read(1) and not later.read(1),'Unexpected bytes past the credit movie')
    require(found,'The prepared credit film has no changed source window')
    return found


def compare_unedited(original, later, remaining, check):
    while remaining:
        check()
        count = min(remaining,BLOCK)
        a,b = original.read(count),later.read(count)
        require(len(a)==count and a==b,'Prepared Spirit Hunter footage changed outside its qualified samples')
        remaining -= count


def decoded_frames(decoder, path, log, check):
    args=('-v','error','-nostdin','-err_detect','explode','-xerror','-protocol_whitelist','file','-f','mov',
          '-threads','2','-copyts','-i',path,'-map','0:v:0','-an','-fps_mode','passthrough','-enc_time_base:v','demux',
          '-threads:v','1','-pix_fmt','yuv420p','-c:v','rawvideo','-f','framehash','-hash','sha256','-')
    raw=trace(decoder,args,log,check,maximum=2*BLOCK)
    require(b'#dimensions 0: 1920x1080' in raw and b'#tb 0: 1/30000' in raw,
            'Unexpected credit film picture geometry or clock')
    data=[tuple(field.strip() for field in line.split(b',')) for line in raw.splitlines() if not line.startswith(b'#')]
    require(all(len(row)==6 and row[0]==b'0' and row[4]==b'3110400' and len(row[5])==64 for row in data),
            'Unreadable Spirit Hunter credit decoder output')
    return data


def validate(stock, edited, record, decoder, scratch, check):
    wanted = compare_carriers(stock,edited,record,check)
    a=decoded_frames(decoder,stock,scratch/'baseline.txt',check)
    b=decoded_frames(decoder,edited,scratch/'prepared.txt',check)
    require(len(a)==len(b)==3746,'Spirit Hunter credit frame count changed')
    require(all(first[:-1]==second[:-1] for first,second in zip(a,b,strict=True)),
            'Spirit Hunter credit frame timing changed')
    require([i for i,(first,second) in enumerate(zip(a,b,strict=True)) if first!=second]==wanted,
            'Spirit Hunter changed frames must match the qualified sample window boundaries')


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    chosen=selections(plan,extras)
    if not chosen:
        yield outputs,extras
        return
    require((profile['profile_id'],profile['version'])==PROFILE,'Select the exact Spirit Hunter credits recipe','lineage')
    baseline={row['name']:row for row in outputs}
    replacements={}
    records=catalog()
    with TemporaryDirectory(dir=scratch,prefix='sn-ng-stock-credit-slots-') as directory, trusted_tools(check) as (decoder,_):
        for name,upload in chosen.items():
            record=records[name]
            row=baseline.get(name,{})
            require(name in originals and (row.get('size'),row.get('sha256'))==(record['size'],record['stock_sha256']),
                    'Prepared credits conflict with another export','lineage')
            room=Path(directory)/Path(name).stem
            room.mkdir()
            proof={field:upload[field] for field in ('size','sha256')}
            media=room/'prepared.mp4'
            checked_copy(upload['source'],media,proof,record['size'],check,code='upload_changed')
            stock=Path(originals[name])
            with open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True):
                validate(stock,media,record,decoder,room,check)
            replacements[name]={**row,**proof,'path':media}
        consumed={upload['path'] for upload in chosen.values()}
        yield [replacements.get(row['name'],row) for row in outputs], [row for row in extras if row['path'] not in consumed]

@contextmanager
def after_everlasting(previous,profile,plan,outputs,originals,extras,scratch,check):
    with previous(profile,plan,outputs,originals,extras,scratch,check) as (native,remaining):
        with prepare(profile,plan,native,originals,remaining,scratch,check) as result:
            yield result
