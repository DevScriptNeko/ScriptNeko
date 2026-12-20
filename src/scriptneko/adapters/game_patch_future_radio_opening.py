# SPDX-License-Identifier: GPL-3.0-only
"""Authorize fixed MP4 sample edits for two exact Future Radio openings."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_tokyo_babel_mpeg import checked_copy, trace, trusted_tools
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_future_radio_plain_graphics:steam-windows-exact-plain-textures-and-openings','1.1.0')
PREFIX = 'scriptneko-future-radio-opening'
BASE = 'The Future Radio and the Artificial Pigeons_Data/StreamingAssets/video'
STOCK = Path(__file__).with_name('future_radio_opening_catalog.json')
SLOTS = {locale:f'{BASE}/{locale}/opning.mp4' for locale in ('cn','tc')}
CHUNK = 1024**2


def require(valid,message,code='invalid'):
    if not valid:
        raise GameAssetError(code,message)


def catalogue():
    return json.loads(STOCK.read_bytes())['movies']


def selections(plan,uploads):
    chosen = {}
    captured = {row['name']:row for row in plan['files'] if row['name']==row['path']}
    for upload in uploads:
        folder, _, name = upload['path'].partition('/')
        if folder.casefold() != PREFIX:
            continue
        slot = name.removesuffix('.mp4')
        selected = SLOTS.get(slot)
        require(folder==PREFIX and name==slot+'.mp4' and selected and slot not in chosen,
                'Choose a unique qualified Future Radio opening')
        row = catalogue()[slot]
        capture = captured.get(selected,{})
        require((capture.get('size'),capture.get('sha256')) == (row['size'],row['stock_sha256']),
                'Capture the exact Future Radio opening with the qualified recipe','lineage')
        require(upload['size']==row['size'],'The prepared opening must preserve its exact file size','limit')
        chosen[slot] = upload
    return chosen


def same_ranges(stock, edited, record, check):
    wanted = {'size':record['size'],'sha256':record['stock_sha256']}
    with (open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True) as a,
          edited.open('rb') as b):
        require(hash_stream(a,record['size'],check)==wanted,'Captured Future Radio stock changed','source_changed')
        a.seek(0)
        cursor = 0
        for start,size in (*record['ranges'],(record['size'],0)):
            require(cursor<=start<=start+size<=record['size'],'Invalid confirmed Future Radio sample ranges')
            remaining = start-cursor
            while remaining:
                check()
                count = min(remaining,CHUNK)
                older, later = a.read(count), b.read(count)
                require(len(older)==count and older==later,'Future Radio media changed outside its qualified samples')
                remaining -= count
            if size:
                older, later = a.read(size), b.read(size)
                require(len(older)==len(later)==size and older!=later,'Every sample in the qualified group must be authored')
            cursor = start+size
        require(not a.read(1) and not b.read(1),'Unexpected bytes after the Future Radio opening')


def frames(decoder, movie, output, check):
    args = ('-v','error','-nostdin','-err_detect','explode','-xerror','-protocol_whitelist','file','-f','mov',
            '-threads','2','-copyts','-i',movie,'-map','0:v:0','-an','-fps_mode','passthrough','-enc_time_base:v','demux',
            '-threads:v','1','-pix_fmt','yuv420p','-c:v','rawvideo','-f','framehash','-hash','sha256','-')
    raw = trace(decoder,args,output,check,maximum=2*CHUNK)
    require(b'#dimensions 0: 1280x720' in raw and b'#tb 0: 1/90000' in raw,
            'Unexpected Future Radio decoder frame geometry or clock')
    rows = [tuple(cell.strip() for cell in row.split(b',')) for row in raw.splitlines() if not row.startswith(b'#')]
    require(all(len(row)==6 and row[0]==b'0' and row[4]==b'1382400' and len(row[5])==64 for row in rows),
            'Unreadable Future Radio decoded frame table')
    return rows


def validate(stock, edited, record, decoder, room, check):
    same_ranges(stock,edited,record,check)
    a = frames(decoder,stock,room/'stock-frames.txt',check)
    b = frames(decoder,edited,room/'edited-frames.txt',check)
    require(len(a)==len(b)==record['frame_count'],'Future Radio frame count changed')
    changed = [index for index,(original,current) in enumerate(zip(a,b,strict=True)) if current!=original]
    require(all(original[:-1]==current[:-1] for original,current in zip(a,b,strict=True)),
            'Future Radio decoded frame timing changed')
    require(changed==list(range(record['first'],record['stop'])),
            'Future Radio changed frames must match the qualified opening group')


@contextmanager
def prepare(profile,plan,outputs,originals,extras,scratch,check):
    items = selections(plan,extras)
    if not items:
        yield outputs,extras
        return
    require((profile['profile_id'],profile['version'])==PROFILE,'Select the qualified Future Radio opening recipe','lineage')
    amended = {}
    baseline = {row['name']:row for row in outputs}
    with TemporaryDirectory(dir=scratch,prefix='sn-future-radio-prepare-') as directory, trusted_tools(check) as (decoder,_):
        for slot,upload in items.items():
            record = catalogue()[slot]
            name = SLOTS[slot]
            row = baseline.get(name,{})
            require((row.get('size'),row.get('sha256'))==(record['size'],record['stock_sha256']),
                    'Future Radio authored opening conflicts with another output','conflict')
            location = Path(directory)/slot
            location.mkdir()
            proof = {key:upload[key] for key in ('size','sha256')}
            media = location/'verified.mp4'
            checked_copy(upload['source'],media,proof,record['size'],check,code='upload_changed')
            stock = Path(originals[name])
            with open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True):
                validate(stock,media,record,decoder,location,check)
            amended[name] = {**row,**proof,'path':media}
        consumed = {row['path'] for row in items.values()}
        yield [amended.get(row['name'],row) for row in outputs],[row for row in extras if row['path'] not in consumed]
