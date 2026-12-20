# SPDX-License-Identifier: GPL-3.0-only
"""Bound and route user-supplied TrueType donors for two exact Slay font roles."""

from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from struct import error as StructError, unpack_from
from tempfile import TemporaryDirectory

from PIL import ImageFont
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta import BLOCK
from scriptneko.game_patches.reader import hash_stream


PREFIX = 'scriptneko-slay-fonts'
COVERED = 'ĄĆĘŁŃÓŚŹŻąćęłńóśźż'
MAX_DONOR = 16*1024**2
ROLES = {
    'east-sea.ttf': ('game/gui/fonts/EastSeaDokdo-Regular.ttf',3177240,
                     '0ef905eb6995c8ce7b39e6c89b59eaf41f558c3996eb16d2c883972baa07437b'),
    'kelmscott.ttf': ('game/gui/fonts/KelmscottRomanNF.ttf',87756,
                      '5d10a7e7b89c6269ca062726167757bb1ead0ae1706ac0aa7c7d745823d0675d'),
}
PATHS = {name for name,_,_ in ROLES.values()}


def need(ok, message, code='invalid'):
    if not ok:
        raise GameAssetError(code,message)


def tables(raw):
    version,count = unpack_from('>4sH',raw)
    need(version==b'\x00\x01\x00\x00' and 10<=count<=128 and 12+16*count<=len(raw),
         'Choose one bounded standalone TrueType outline font')
    result = {}
    intervals = []
    for ordinal in range(count):
        tag,_,offset,size = unpack_from('>4sIII',raw,12+16*ordinal)
        need(tag not in result and 12+16*count<=offset<=offset+size<=len(raw),
             'TrueType table range exceeds the donor font')
        result[tag]=(offset,size)
        if size:
            intervals.append((offset,offset+size))
    intervals.sort()
    need(all(a[1]<=b[0] for a,b in zip(intervals,intervals[1:])),'TrueType donor contains overlapping tables')
    for tag,minimum in {b'head':54,b'cmap':4,b'maxp':6,b'loca':4,b'glyf':1,b'hhea':36,
                        b'hmtx':4,b'name':6,b'OS/2':78,b'post':32}.items():
        need(result.get(tag,(0,0))[1]>=minimum,'Required TrueType table is missing or truncated')
    need(b'CFF ' not in result and b'CFF2' not in result,'Choose TrueType outlines for this font slot')
    return result


def glyph(raw,start,end,format_,codepoint):
    if format_==12:
        size,_,groups = unpack_from('>III',raw,start+4)
        need(start+16+groups*12<=start+size<=end,'Invalid TrueType format 12 glyph map')
        low,high = 0,groups
        while low<high:
            middle = (low+high)//2
            left,right,first = unpack_from('>III',raw,start+16+12*middle)
            if left<=codepoint<=right:
                return first+codepoint-left
            if codepoint<left:
                high = middle
            else:
                low = middle+1
    elif format_==4:
        size,_,twice = unpack_from('>HHH',raw,start+2)
        segments = twice//2
        limit = start+size
        need(segments>0 and 2*segments==twice and start+16+8*segments<=limit<=end,'Invalid TrueType format 4 glyph map')
        ends = start+14
        begins = ends+2*segments+2
        for index in range(segments):
            item = 2*index
            last = unpack_from('>H',raw,ends+item)[0]
            first = unpack_from('>H',raw,begins+item)[0]
            if first<=codepoint<=last:
                adjustment = unpack_from('>h',raw,begins+2*segments+item)[0]
                field = begins+4*segments+item
                relocation = unpack_from('>H',raw,field)[0]
                if not relocation:
                    return (codepoint+adjustment)&0xffff
                hit = field+relocation+2*(codepoint-first)
                need(hit+2<=limit,'Invalid TrueType glyph index range')
                entry = unpack_from('>H',raw,hit)[0]
                return (entry+adjustment)&0xffff if entry else 0
    return 0


def validate(raw):
    need(type(raw) is bytes and BLOCK<=len(raw)<=MAX_DONOR,'Prepared Slay TrueType fonts require 64 KiB to 16 MiB')
    try:
        dictionary = tables(raw)
        head,_ = dictionary[b'head']
        need(unpack_from('>I',raw,head+12)[0]==0x5f0f3cf5,'Invalid TrueType font header')
        maxp,_ = dictionary[b'maxp']
        count = unpack_from('>H',raw,maxp+4)[0]
        need(count>len(COVERED),'Insufficient TrueType glyphs')
        cmap,cmap_size = dictionary[b'cmap']
        version,entries = unpack_from('>HH',raw,cmap)
        need(version==0 and 4+8*entries<=cmap_size,'Invalid TrueType character map')
        sources = set()
        for ordinal in range(entries):
            platform,encoding,offset = unpack_from('>HHI',raw,cmap+4+8*ordinal)
            need(offset+2<=cmap_size,'Invalid TrueType character map offset')
            form = unpack_from('>H',raw,cmap+offset)[0]
            if (platform==0 or (platform==3 and encoding in (1,10))) and form in (4,12):
                sources.add((cmap+offset,form))
        letters = (*range(32,127),*map(ord,COVERED))
        need(all(any(0<glyph(raw,start,cmap+cmap_size,form,code)<count for start,form in sources) for code in letters),
             'Prepared font does not cover printable ASCII and all Polish letters')
        with BytesIO(raw) as stream:
            rendered = ImageFont.truetype(stream,32)
            need(all(rendered.getmask(char).getbbox() is not None for char in COVERED),
                 'Prepared Polish glyphs cannot be rendered')
    except (OSError,StructError,OverflowError) as fault:
        raise GameAssetError('invalid','Prepared font does not open as a standalone TrueType face') from fault
    return {'size':len(raw),'sha256':sha256(raw).hexdigest()}


def selections(plan, uploads, permitted):
    captured = {row['name']:row for row in plan['files'] if row['name']==row['path']}
    direct = {name.casefold() for name in PATHS}
    selected = {}
    for row in uploads:
        prefix,_,slot = row['path'].partition('/')
        need(not (permitted and row['path'].casefold() in direct),'Use the prepared font slot for this native file')
        if prefix.casefold()!=PREFIX:
            continue
        need(permitted and prefix==PREFIX and slot in ROLES and slot not in selected,
             'Choose one known donor for each Slay font role')
        target,size,pin = ROLES[slot]
        source = captured.get(target,{})
        need((source.get('size'),source.get('sha256'))==(size,pin),'The original Slay font source differs','source_changed')
        need(BLOCK<=row['size']<=MAX_DONOR,'Prepared Slay TrueType fonts require 64 KiB to 16 MiB','limit')
        needed_stock = BLOCK + row['size'] % BLOCK
        need(needed_stock<=size,'The donor’s final block exceeds the original font’s stock-relative transport','limit')
        selected[slot] = row
    return selected


@contextmanager
def prepare(plan, outputs, extras, scratch, checkpoint, copy_field):
    chosen = selections(plan,extras,True)
    if not chosen:
        yield outputs,extras
        return
    by_name = {row['name']:row for row in outputs}
    revised = {}
    with TemporaryDirectory(dir=scratch,prefix='sn-slay-font-donors-') as folder:
        room = Path(folder)
        for slot,upload in chosen.items():
            target,size,pin = ROLES[slot]
            original = by_name.get(target,{})
            need((original.get('size'),original.get('sha256'))==(size,pin),'Export changed the original font source','conflict')
            path = Path(upload['source'])
            with open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True) as stream:
                record = {key:upload[key] for key in ('size','sha256')}
                need(hash_stream(stream,MAX_DONOR,checkpoint)==record,'The prepared font upload changed','upload_changed')
                stream.seek(0)
                raw = stream.read(MAX_DONOR+1)
            need(validate(raw)==record,'The prepared font fingerprint differs','upload_changed')
            destination = room/slot
            destination.write_bytes(raw)
            revised[target] = dict(original,**record,path=destination,**{copy_field:((0,0,4),)})
        yield [revised.get(row['name'],row) for row in outputs],[row for row in extras if row not in chosen.values()]
