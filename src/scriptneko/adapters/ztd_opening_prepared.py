# SPDX-License-Identifier: GPL-3.0-only
"""Review a prepared ZTD VP9 opening donor before changing a stock carrier."""
from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from .game_patch_cinderella_compact import checked_copy
from .game_patch_tokyo_babel_mpeg import trace, trusted_tools
from .trails_vp9_media import require
from . import trails_vp9_ebml as ebml
from . import ztd_opening_indexed as indexed
from . import ztd_opening_slots as slots


def identity(profile):
    return (profile['profile_id'],profile['version']) if isinstance(profile,Mapping) else tuple(profile)


def selections(plan, extras, current):
    reserved = frozenset(name.casefold() for name in slots.SLOTS.values())
    selected = [row for row in extras if row['path'].partition('/')[0].casefold()==slots.PREFIX]
    unrelated = any(row['path'].casefold() in reserved for row in extras)
    if not selected and not unrelated:
        return {}
    enabled = identity(current()) == slots.PROFILE
    require(not (enabled and unrelated),'Whole ZTD video uploads conflict with the bounded opening recipe','conflict')
    if not selected:
        return {}
    require(enabled,'Choose the optional ZTD prepared openings recipe','lineage')
    records = slots.catalogue()
    chosen = {}
    for upload in selected:
        label = slots.UPLOADS.get(upload['path'])
        require(label is not None and label not in chosen,'Choose one donor per exact ZTD opening','conflict')
        name, record = slots.SLOTS[label], records[label]
        matched = [(row['size'],row['sha256']) for row in plan['files'] if row['name']==row['path']==name]
        require(matched==[(record['size'],record['sha256'])],'Capture the exact selected ZTD opening','lineage')
        require(type(upload['size']) is int and slots.IVF.size<upload['size']<=slots.MAX_DONOR,
                'Prepared ZTD opening exceeds its byte budget','limit')
        chosen[label] = upload
    return chosen


def packets(donor):
    raw = donor.read_bytes()
    require(slots.IVF.size<len(raw)<=slots.MAX_DONOR,'Invalid ZTD donor extent','limit')
    stamp = slots.IVF.unpack_from(raw)
    expected = (b'DKIF',0,slots.IVF.size,b'VP90',*slots.DIM,*slots.RATE,slots.STOP-slots.RESTART)
    require(stamp[:9]==expected,'ZTD donor must be the exact size, codec, frame count and clock')
    at = slots.IVF.size
    result = []
    for i in range(slots.STOP-slots.RESTART):
        require(at+slots.PACKET.size<=len(raw),'Truncated ZTD IVF packet')
        amount, idx = slots.PACKET.unpack_from(raw,at)
        at += slots.PACKET.size
        require(idx==i and 0<amount<=len(raw)-at,'Unexpected ZTD IVF packet clock or extent')
        result.append(raw[at:at+amount])
        at += amount
    require(at==len(raw),'Unexpected bytes at the end of the ZTD donor')
    try:
        indexed.check_keys(result)
    except ValueError:
        require(False,'Invalid VP9 restart keyframe topology')
    return result


def stock_ivf(raw, rows, target):
    with target.open('xb') as stream:
        stream.write(slots.IVF.pack(b'DKIF',0,slots.IVF.size,b'VP90',*slots.DIM,*slots.RATE,len(rows),0))
        for idx,row in enumerate(rows):
            track, at = ebml.vint(raw,int(row['pos']),len(raw))
            payload = raw[at+3:at+3+int(row['size'])]
            require(track==1 and raw[at+2]==(0x80 if idx==0 else 0)
                    and row['data_hash']=='SHA256:'+sha256(payload).hexdigest(),
                    'ZTD stock VP9 packet no longer matches its qualified group','source_changed')
            stream.write(slots.PACKET.pack(len(payload),idx))
            stream.write(payload)


def signatures(decoder, source, output, check, *, mask=None):
    args = ('-v','error','-nostdin','-xerror','-err_detect','explode','-protocol_whitelist','file','-f','ivf',
            '-threads','2','-i',source,'-map','0:v:0','-an',*(('-vf',mask) if mask else ()),
            '-fps_mode','passthrough','-threads:v','1','-f','framehash','-hash','sha256','-')
    raw = trace(decoder,args,output,check,maximum=256*1024)
    require(b'#dimensions 0: 1280x720' in raw,'Unexpected decoded ZTD dimensions')
    return [line.rsplit(b',',1)[-1].strip() for line in raw.splitlines() if not line.startswith(b'#')]


def validated_donor(decoder, stock, donor, variant, room, check):
    prepared = packets(donor)
    native = room/'stock.ivf'
    stock_ivf(stock,variant['packets'],native)
    old = signatures(decoder,native,room/'stock.frames',check)
    following = signatures(decoder,donor,room/'prepared.frames',check)
    require(len(old)==slots.STOP-slots.FIRST and len(following)==slots.STOP-slots.RESTART
            and sha256(b'\n'.join(old)).hexdigest()==variant['native_frame_sha256'],
            'ZTD qualified central group changed','source_changed')
    prefix = slots.RESTART-slots.FIRST
    changes = {index for index,(before,after) in enumerate(zip(old[prefix:],following,strict=True)) if before!=after}
    require(changes and changes <= set(slots.EDIT),'ZTD donor changed frames outside its approved interval')
    x,y,w,h = slots.BOX
    mask = f'drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill'
    require(signatures(decoder,native,room/'stock-masked.frames',check,mask=mask)[prefix:]
            == signatures(decoder,donor,room/'prepared-masked.frames',check,mask=mask),
            'ZTD donor changed pixels outside its qualified caption rectangle')
    return prepared


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    chosen = selections(plan,extras,lambda:profile)
    if not chosen:
        yield outputs, extras
        return
    records = slots.catalogue()
    baseline = {row['name']:row for row in outputs}
    revised = {}
    with TemporaryDirectory(dir=scratch,prefix='sn-ztd-opening-') as temporary, trusted_tools(check) as (decoder,_):
        for language,upload in chosen.items():
            record,name = records[language],slots.SLOTS[language]
            original = Path(originals[name])
            expected = {'sha256':record['sha256'],'size':record['size']}
            row = baseline.get(name,{})
            require(all(row.get(k)==v for k,v in expected.items()),
                    'Prepared ZTD opening conflicts with another export','conflict')
            room = Path(temporary)/language
            room.mkdir()
            donor = room/'prepared.ivf'
            checked_copy(upload['source'],donor,{key:upload[key] for key in ('size','sha256')},slots.MAX_DONOR,check)
            with open_readonly(original.parent,original.name,prevent_changes=True,writable_parents=True) as source:
                require(hash_stream(source,expected['size'],check)==expected,'ZTD stock carrier changed','source_changed')
                source.seek(0)
                stock=source.read(expected['size'])
            replacement=validated_donor(decoder,stock,donor,record,room,check)
            localized=room/'localized.webm'
            try:
                with localized.open('xb') as output:
                    indexed.replace(stock,record['packets'][slots.RESTART-slots.FIRST:],replacement,output)
            except (KeyError,ValueError,OverflowError) as error:
                require(False,f'ZTD opening cannot preserve its native movie indexes ({type(error).__name__})')
            with localized.open('rb') as output:
                verified=hash_stream(output,expected['size']+slots.MAX_DONOR,check)
            revised[name]={**row,**verified,'path':localized}
        consumed={row['path'] for row in chosen.values()}
        yield [revised.get(row['name'],row) for row in outputs],[row for row in extras if row['path'] not in consumed]


@contextmanager
def after(previous, profile, plan, originals, scratch, check):
    with previous as (outputs,extras):
        with prepare(profile,plan,outputs,originals,extras,scratch,check) as amended:
            yield amended
