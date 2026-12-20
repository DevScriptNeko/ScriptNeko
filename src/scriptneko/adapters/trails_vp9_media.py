# SPDX-License-Identifier: GPL-3.0-only
"""Private ScriptNeko host adapter for verified Trails VP9 intervals."""

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
from pathlib import Path
from struct import Struct
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_cinderella_compact import checked_copy
from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trace, trusted_tools
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from . import trails_vp9_fpac as plain_fpac_rebuild

from . import trails_vp9_ebml as ebml
from . import trails_vp9_splice as splice
from . import trails_vp9_transport as transport


PROFILE = ('profile_trails_sky_1st:steam-windows-26315989-en-prepared-webm', '1.1.0')
PREFIX = 'scriptneko-trails-vp9'
CATALOGUE = Path(__file__).with_name('trails_vp9_catalogue.json')
IVF = Struct('<4sHH4sHHIIII')
PACKET = Struct('<IQ')
MAX_DONOR = 40*1024**2
MAX_MOVIE = 256*1024**2
MAX_CARRIER = 384*1024**2


def require(condition, detail, code='invalid'):
    if not condition:
        raise GameAssetError(code, detail)


def catalogue():
    return json.loads(CATALOGUE.read_bytes())['slots']


def matching(profile):
    return (profile.get('profile_id'),profile.get('version'))==PROFILE


def selections(plan, uploads, profile_lookup):
    selected=[upload for upload in uploads if upload['path'].partition('/')[0].casefold()==PREFIX]
    if not selected:
        return {}
    require(matching(profile_lookup()),'Select the qualified Trails prepared-media recipe','lineage')
    captured={row['name']:row for row in plan['files'] if row['name']==row['path']}
    slots=catalogue()
    result={}
    for upload in selected:
        folder, _, filename=upload['path'].partition('/')
        label=filename.removesuffix('.ivf')
        require(folder==PREFIX and filename==label+'.ivf' and label in slots and label not in result,
                'Choose one distinct prepared VP9 slot')
        row=slots[label]
        carrier=captured.get(row['carrier'],{})
        require(carrier.get('sha256')==row['carrier_sha256'] and carrier.get('size')==row['carrier_bytes'],
                'Capture the exact Trails carrier for the prepared media','lineage')
        require(IVF.size < upload['size'] <= MAX_DONOR,'The prepared VP9 group exceeds its private limit','limit')
        result[label]=upload
    return result


def ivf_packets(path, count):
    data=path.read_bytes()
    require(IVF.size <= len(data) <= MAX_DONOR,'Invalid IVF length')
    signature, version, width, codec, x, y, rate, scale, frames, _=IVF.unpack_from(data)
    require((signature,version,width,codec,x,y,frames)==(b'DKIF',0,32,b'VP90',1920,1080,count)
            and (rate,scale) in ((30000,1001),(30,1)), 'Invalid IVF VP9 declaration')
    packets=[]
    offset=IVF.size
    for index in range(count):
        require(offset+PACKET.size<=len(data),'Truncated IVF packet header')
        size, timestamp=PACKET.unpack_from(data,offset)
        offset+=PACKET.size
        require(timestamp==index and 0<size<=len(data)-offset,'Invalid IVF packet extent or sequence')
        packets.append(data[offset:offset+size])
        offset+=size
    require(offset==len(data),'Unexpected trailing IVF data')
    return rate,scale,packets


def stock_gop(stock, records, location, rate, scale):
    with location.open('xb') as donor:
        donor.write(IVF.pack(b'DKIF',0,IVF.size,b'VP90',1920,1080,rate,scale,len(records),0))
        for index,row in enumerate(records):
            base=int(row['pos'])
            track, flags=ebml.vint(stock,base,len(stock))
            count=int(row['size'])
            require(track==1 and stock[flags+2] == (0x80 if index==0 else 0),'Unexpected exact-stock VP9 block')
            payload=stock[flags+3:flags+3+count]
            require(len(payload)==count and sha256(payload).hexdigest()==row['data_hash'].split(':',1)[1],
                    'Exact-stock VP9 packet no longer matches the approved extent','source_changed')
            donor.write(PACKET.pack(count,index))
            donor.write(payload)


def frame_signatures(decoder, movie, out, check, *, mask):
    filter_args=('-vf',mask) if mask else ()
    args=('-v','error','-nostdin','-xerror','-err_detect','explode','-protocol_whitelist','file','-f','ivf',
          '-threads','2','-i',movie,'-map','0:v:0','-an',*filter_args,'-fps_mode','passthrough',
          '-threads:v','1','-f','framehash','-hash','sha256','-')
    data=trace(decoder,args,out,check,maximum=256*1024)
    require(b'#dimensions 0: 1920x1080' in data,'Unexpected decoded VP9 dimensions')
    return [line.rsplit(b',',1)[-1].strip() for line in data.splitlines() if not line.startswith(b'#')]


def approved_gop(decoder, movie, donor, row, room, check):
    parts=row['packets']
    rate,scale,replacement=ivf_packets(donor,len(parts))
    if (rate,scale)!=tuple(row['rate']):
        raise GameAssetError('invalid','The VP9 donor clock differs from the exact stock group')
    original=room/'stock-verify.ivf'
    stock_gop(movie,parts,original,rate,scale)
    left=frame_signatures(decoder,original,room/'stock-frames',check,mask=None)
    right=frame_signatures(decoder,donor,room/'donor-frames',check,mask=None)
    require(len(left)==len(right)==len(parts),'VP9 group decoded a different frame count')
    changed=[index for index,(one,two) in enumerate(zip(left,right,strict=True)) if one!=two]
    require(changed==row['local_edit_frames'],'The VP9 donor changed frames outside the qualified slot')
    x,y,w,h=row['roi_xywh']
    mask=f'drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill'
    require(frame_signatures(decoder,original,room/'stock-masked',check,mask=mask)
            == frame_signatures(decoder,donor,room/'donor-masked',check,mask=mask),
            'The VP9 donor changed pixels outside its qualified graphic or caption rectangle')
    return replacement


def read_member(source, size, name):
    item=transport.member_entry(source,size,name)
    require(0<item.length<=MAX_MOVIE,'The private WebM source exceeds its accepted size','limit')
    source.seek(item.offset)
    body=source.read(item.length)
    require(len(body)==item.length,'The archived WebM source is truncated','source_changed')
    return body


@contextmanager
def prepare(profile,plan,outputs,originals,extras,scratch,check):
    chosen=selections(plan,extras,lambda:profile)
    if not chosen:
        yield outputs,extras
        return
    rows=catalogue()
    baseline={row['name']:row for row in outputs}
    replacements={}
    sources={}
    with TemporaryDirectory(dir=scratch,prefix='sn-trails-prepared-vp9-') as path, ExitStack() as stack:
        room=Path(path)
        tool,_=stack.enter_context(trusted_tools(check))
        for label, upload in chosen.items():
            item=rows[label]
            carrier=item['carrier']
            if carrier not in sources:
                original=Path(originals[carrier])
                source=stack.enter_context(open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True))
                seal=hash_stream(source,MAX_CARRIER,check)
                require(seal=={'size':item['carrier_bytes'],'sha256':item['carrier_sha256']},
                        'Captured Trails FPAC changed','source_changed')
                require(carrier in baseline and all(baseline[carrier].get(key)==seal[key] for key in ('size','sha256')),
                        'Prepared media conflicts with another native Trails output','conflict')
                sources[carrier]=source
            location=room/label
            location.mkdir()
            donor=location/'donor.ivf'
            checked_copy(upload['source'],donor,{key:upload[key] for key in ('size','sha256')},MAX_DONOR,check)
            stock=read_member(sources[carrier],item['carrier_bytes'],item['member'])
            require(sha256(stock).hexdigest()==item['stock_webm_sha256'],'The archived WebM fingerprint differs','source_changed')
            parts=approved_gop(tool,stock,donor,item,location,check)
            movie=location/'edited.webm'
            with movie.open('xb') as result:
                splice.replace(stock,item['packets'],parts,result)
            replacements.setdefault(carrier,{})[item['member']]=stack.enter_context(movie.open('rb'))
        updates={}
        for carrier,movies in replacements.items():
            target=room/Path(carrier).name
            long_movie='movie_en/webm/sora_1st_ed.webm'
            with target.open('xb') as output:
                plain_fpac_rebuild.rebuild_streams(sources[carrier],output,baseline[carrier]['size'],movies,
                    max_replacement_bytes=MAX_MOVIE if long_movie in movies else plain_fpac_rebuild.MAX_REPLACEMENT_BYTES)
            with target.open('rb') as patched:
                proof=hash_stream(patched,MAX_CARRIER,check)
            updates[carrier]={**baseline[carrier],**proof,'path':target}
        consumed={row['path'] for row in chosen.values()}
        yield [updates.get(row['name'],row) for row in outputs],[row for row in extras if row['path'] not in consumed]


def delta_applies(profile,name,path):
    return matching(profile) and name==path and name in {row['carrier'] for row in catalogue().values()}


@contextmanager
def after(previous,*args):
    _runtime,profile,plan,_outputs,originals,_extras,scratch,check=args[-8:]
    with previous(*args) as (outputs, extras):
        with prepare(profile,plan,outputs,originals,extras,scratch,check) as result:
            yield result


def write_delta(original,edited,destination,*,name,original_size,output_size,checkpoint):
    qualified={row['member'] for row in catalogue().values() if row['carrier']==name}
    changed={}
    for member in qualified:
        checkpoint()
        before=read_member(original,original_size,member)
        after=read_member(edited,output_size,member)
        if before!=after:
            changed[member]=None
    return transport.encode(original,edited,destination,original_size,output_size,changed,checkpoint)
