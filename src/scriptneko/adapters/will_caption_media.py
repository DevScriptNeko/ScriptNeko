# SPDX-License-Identifier: GPL-3.0-only
"""Bounded, source-bound AVC donor groups for the five exact WILL 1080p files."""

from bisect import bisect_right
from collections import Counter, defaultdict
from contextlib import contextmanager
from hashlib import sha256
from itertools import groupby
import json
import os
from pathlib import Path
from struct import pack, unpack_from
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .game_patch_tokyo_babel_mpeg import trace, trusted_tools


PROFILE=('profile_will_names_en:windows-native-five-prepared-caption-groups-v2','1.1.0')
SECOND_PROFILE=('profile_will_names_en:windows-native-two-staff-a-caption-groups', '1.2.0')
SECOND_SLOT='staff_a-credit-2460.mp4'
SECOND_BOUNDS=(2460,2520)
PATH='WILL_Data/StreamingAssets/Data/'
PREFIX='scriptneko-will-captions'
TABLE=Path(__file__).with_name('will_caption_scope.json')
TABLE_PIN='a83968552f02add369b35727e8ee9dcb5443920c38025e95ac69d512e26d4d63'
CAP=384*1024**2
DONOR_CAP=8*1024**2
CLOCK,STEP=60_000,1000


def require(condition, message, code='invalid'):
    if not condition:
        raise GameAssetError(code,message)


def scope():
    raw=TABLE.read_bytes()
    require(0<len(raw)<128*1024 and sha256(raw).hexdigest()==TABLE_PIN,'WILL native caption scope changed','lineage')
    return json.loads(raw)


def selections(plan, uploads, lookup):
    tagged=[row for row in uploads if row['path'].partition('/')[0].casefold()==PREFIX]
    if not tagged:
        return {}
    profile=lookup()
    identity = profile['profile_id'],profile['version']
    require(identity in (PROFILE,SECOND_PROFILE),'Choose the exact WILL caption group recipe','lineage')
    slots,captures,result=scope(),{row['name']:row for row in plan['files'] if row['name']==row['path']},{}
    if identity == SECOND_PROFILE:
        slots[SECOND_SLOT] = dict(slots['staff_a.mp4'], movie='staff_a.mp4', frames=SECOND_BOUNDS)
    for row in tagged:
        prefix,_,name=row['path'].partition('/')
        require(prefix==PREFIX and name in slots and name not in result,'Unknown or repeated WILL caption group')
        facts=slots[name]
        captured=captures.get(PATH+facts.get('movie',name),{})
        require((captured.get('size'),captured.get('sha256'))==(facts['size'],facts['sha256']),
                'Capture the exact WILL source movie before adding prepared pictures','lineage')
        require(0<row['size']<=DONOR_CAP,'Prepared WILL group exceeds its compact upload bounds','limit')
        result[name]=(row,facts)
    return result


def boxes(data, *, top=False):
    cursor=0
    view=memoryview(data)
    while cursor<len(view):
        require(cursor+8<=len(view),'Truncated WILL MP4 atom')
        size,kind=unpack_from('>I4s',view,cursor)
        head=8
        if size==1:
            require(top and kind==b'mdat' and cursor+16<=len(view),'Unknown extended-size WILL atom')
            size,=unpack_from('>Q',view,cursor+8)
            head=16
        elif top and kind==b'mdat':
            raise GameAssetError('invalid','WILL requires its native extended-size mdat')
        require(head<=size<=len(view)-cursor,'WILL MP4 atom escapes its parent')
        yield kind,view[cursor+head:cursor+size],cursor,head
        cursor+=size


def box(kind, data):
    return pack('>I4s',8+len(data),kind)+bytes(data)


def ordinary(data):
    return ((kind,blob) for kind,blob,_,_ in boxes(data))


def rows(data,stride):
    require(len(data)>=8 and data[:4]==bytes(4),'Unsupported WILL MP4 table flags')
    count,=unpack_from('>I',data,4)
    require(0<count<=30_000 and len(data)==8+count*stride,'Invalid WILL MP4 table extent')
    return count


def nals(data):
    result=[]
    cursor=0
    while cursor<len(data):
        require(cursor+4<len(data),'Truncated WILL AVC NAL')
        width,=unpack_from('>I',data,cursor)
        end=cursor+4+width
        require(cursor+4<end<=len(data) and not data[cursor+4]&128,'Invalid WILL AVC NAL extent')
        result.append(data[cursor+4:end])
        require(len(result)<=16,'WILL AVC access unit exceeds its NAL count')
        cursor=end
    return result


def dependency(units):
    found={unit[0]>>5 for unit in units if unit[0]&31 in (1,5)}
    require(len(found)==1,'WILL AVC slice dependency is ambiguous')
    return 8 if found=={0} else 0


def packet(data,row):
    first,size=int(row['pos']),int(row['size'])
    require(0<=first<=len(data)-size and size>0,'WILL MP4 sample escapes its stored extent')
    content=data[first:first+size]
    require('SHA256:'+sha256(content).hexdigest()==row['data_hash'],'WILL MP4 sample bytes do not match their packet index')
    return first,content


def composition(data, tracks, bounds, offsets):
    count=rows(data,8)
    parsed=[]
    for times,tick in (unpack_from('>II',data,8+8*i) for i in range(count)):
        require(0<times<=len(tracks)-len(parsed),'WILL composition table exceeds its sample count')
        parsed.extend((tick,)*times)
    require(parsed==[item['pts']-item['dts'] for item in tracks],'WILL stock ctts does not match its decode and presentation clocks')
    first,stop=bounds
    parsed[first:stop]=offsets
    require(len(parsed)==len(tracks) and min(parsed)>=0,'WILL composed ctts offsets are not representable')
    items=[(sum(1 for _ in run),tick) for tick,run in groupby(parsed)]
    return pack('>II',0,len(items))+b''.join(pack('>II',times,tick) for times,tick in items)


def changed_index(data, video, bounds, offsets, old_flags, new_flags):
    found=set()
    first,stop=bounds

    def walk(kind,blob,handler=None):
        if kind==b'trak':
            medium,=(item for name,item in ordinary(blob) if name==b'mdia')
            desc,=(item for name,item in ordinary(medium) if name==b'hdlr')
            require(len(desc)>=12,'Truncated WILL MP4 track handler')
            handler=bytes(desc[8:12])
        if kind in (b'trak',b'mdia',b'minf',b'stbl'):
            return box(kind,b''.join(walk(name,item,handler) for name,item in ordinary(blob)))
        require(kind not in {b'sinf',b'senc',b'saiz',b'saio',b'pssh',b'schm',b'tenc'},'Unsupported protected WILL MP4 metadata')
        if handler==b'vide' and kind in (b'ctts',b'sdtp'):
            require(kind not in found,'Duplicate WILL video dependency or composition table')
            found.add(kind)
            if kind==b'ctts':
                blob=composition(blob,video,bounds,offsets)
            else:
                require(blob[:4]==bytes(4) and len(blob)==len(video)+4 and set(blob[4:])<={0,8}
                        and blob[4+first:4+stop]==old_flags,'WILL stock sdtp does not match native AVC dependencies')
                blob=bytes(blob[:4+first])+new_flags+bytes(blob[4+stop:])
        return box(kind,blob)

    result=b''.join(walk(kind,blob) for kind,blob in ordinary(data))
    require(found=={b'ctts',b'sdtp'},'Missing required WILL video dependency and composition tables')
    return result


def relocated_index(data, anchors, shift, before, after):
    handlers=[]
    edits=[]

    def walk(kind,blob,handler=None):
        if kind==b'trak':
            medium,=(item for name,item in ordinary(blob) if name==b'mdia')
            desc,=(item for name,item in ordinary(medium) if name==b'hdlr')
            handler=bytes(desc[8:12])
            handlers.append(handler)
        if kind in (b'trak',b'mdia',b'minf',b'stbl'):
            return box(kind,b''.join(walk(name,item,handler) for name,item in ordinary(blob)))
        if kind in (b'stco',b'co64'):
            width,kindcode=(4,'I') if kind==b'stco' else (8,'Q')
            count=rows(blob,width)
            offsets=unpack_from(f'>{count}{kindcode}',blob,8)
            require(all(offset in anchors for offset in offsets),'WILL MP4 chunk points outside native sample indices')
            edits.append((handler,kind))
            blob=bytes(blob[:8])+pack(f'>{count}{kindcode}',*(shift(offset) for offset in offsets))
        if handler==b'vide' and kind==b'stsz':
            require(len(blob)==12+4*len(before) and blob[:8]==bytes(8)
                    and unpack_from('>I',blob,8)[0]==len(before)
                    and tuple(before)==unpack_from(f'>{len(before)}I',blob,12),'WILL MP4 sample table changed')
            edits.append((handler,kind))
            blob=bytes(blob[:12])+pack(f'>{len(after)}I',*after)
        return box(kind,blob)

    result=b''.join(walk(kind,blob) for kind,blob in ordinary(data))
    require(handlers==[b'vide',b'soun'] and len(edits)==3 and (b'vide',b'stsz') in edits
            and {handler for handler,kind in edits if kind in (b'stco',b'co64')}==set(handlers),
            'WILL MP4 requires one AVC and one AAC track with exact chunk and sample tables')
    return result


def rebuild(stock, destination, prepared, original, donor, bounds, check):
    first,stop=bounds
    video=original[0]
    clock=sorted(row['pts'] for row in video[first:stop])
    points=[row['pts'] for row in donor]
    require(len(donor)==len(clock)==stop-first and sorted(points)==list(range(0,len(clock)*STEP,STEP))
            and 'K' in video[first]['flags'] and 'K' in video[stop]['flags']
            and 'K' not in ''.join(row['flags'] for row in video[first+1:stop])
            and video[stop]['pts']>clock[-1] and max(row['pts'] for row in video[first-20:first])<clock[0],
            'The prepared WILL donor does not fit the exact isolated AVC group')
    blocks=[tuple(unit for unit in nals(packet(prepared,row)[1]) if unit[0]&31!=6) for row in donor]
    require({unit[0]&31 for unit in blocks[0]}=={5,7,8}
            and all({unit[0]&31 for unit in block}=={1} for block in blocks[1:]),
            'Unexpected WILL authored AVC dependencies')
    replacement=[b''.join(pack('>I',len(unit))+unit for unit in items) for items in blocks]
    layout=list(boxes(stock,top=True))
    require([kind for kind,_,_,_ in layout]==[b'ftyp',b'moov',b'uuid',b'mdat'],
            'WILL stock extended mdat or UUID/XMP atom layout differs')
    _, index, index_at, _=layout[1]
    _, data, mdat_at, head=layout[-1]
    require(head==16 and index_at<mdat_at,'Invalid WILL extended-size media header')
    offsets,starts,ends,original_flags=[0],[],[],bytearray()
    for row, revised in zip(video[first:stop],replacement,strict=True):
        check()
        offset,body=packet(stock,row)
        require(max(mdat_at+head,ends[-1] if ends else 0)<=offset<offset+len(body)<=mdat_at+head+len(data),
                'Bounded WILL AVC access units overlap or escape mdat')
        starts.append(offset)
        ends.append(offset+len(body))
        offsets.append(offsets[-1]+len(revised)-len(body))
        original_flags.append(dependency(nals(body)))
    presentation=[clock[value//STEP] for value in points]
    composition_offsets=[tick-row['dts'] for tick,row in zip(presentation,video[first:stop],strict=True)]
    revised=changed_index(index,video,bounds,composition_offsets,original_flags,bytes(map(dependency,blocks)))
    moov_shift=len(revised)-len(index)

    def shift(position):
        previous=bisect_right(ends,position)
        require((previous==len(starts) or position<=starts[previous]) and mdat_at+head<=position,
                'WILL MP4 chunk escapes a native untouched sample boundary')
        return position+moov_shift+offsets[previous]

    anchors={int(row['pos']) for track in original.values() for row in track}
    sizes=[int(row['size']) for row in video]
    revised_sizes=sizes.copy()
    revised_sizes[first:stop]=map(len,replacement)
    revised=relocated_index(revised,anchors,shift,sizes,revised_sizes)
    require(len(revised)-len(index)==moov_shift,'WILL index table extent changed after relocation')
    copy_ranges=[]
    with destination.open('xb') as output:
        def unchanged(start,end):
            if start<end:
                copy_ranges.append((start,output.tell(),end-start))
                output.write(memoryview(stock)[start:end])

        for name,body,position,header in layout:
            if name==b'moov':
                output.write(box(name,revised))
            elif name==b'mdat':
                output.write(pack('>I4sQ',1,name,len(body)+header+offsets[-1]))
                cursor=position+header
                for lo,hi,edited in zip(starts,ends,replacement,strict=True):
                    unchanged(cursor,lo)
                    output.write(edited)
                    cursor=hi
                unchanged(cursor,position+header+len(body))
            else:
                unchanged(position,position+header+len(body))
    positions=[row[1] for row in copy_ranges]
    for row in [*original[1],*video[:first],*video[stop:]]:
        location,size=int(row['pos']),int(row['size'])
        target=shift(location)
        a,b,extent=copy_ranges[bisect_right(positions,target)-1]
        require(location-a==target-b and 0<=target-b<=extent-size,'A protected WILL MP4 sample is outside exact stock-copy spans')
    return copy_ranges,presentation


def probe(tool,path,log,check):
    args=('-v','error','-protocol_whitelist','file','-f','mov','-show_streams','-show_packets',
          '-show_data_hash','sha256','-of','json',path)
    body=json.loads(trace(tool,args,log,check,maximum=24*1024**2))
    tracks={item['index']:item for item in body['streams']}
    packets=defaultdict(list)
    for row in body['packets']:
        packets[row['stream_index']].append(row)
    return tracks,packets


def frame_trace(decoder,args,log,check):
    # The 13,200-frame 1080p qualification can exceed the general two-track
    # inspection deadline under CPU contention. Keep one fixed, finite bound
    # for this exact decoder path and its small frame-signature output.
    budget=4*1024**2
    environment={key:value for key,value in os.environ.items() if key.upper()!='FFREPORT'}
    deadline=monotonic()+360
    with log.open('xb') as sink,subprocess.Popen([decoder,*args],cwd=decoder.parent,env=environment,
            stdin=subprocess.DEVNULL,stdout=sink,stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as process:
        try:
            while process.poll() is None:
                check()
                require(monotonic()<=deadline and log.stat().st_size<=budget,
                        'WILL offline picture validation exceeded its bounded deadline','decoder_timeout')
                try:
                    process.wait(timeout=.25)
                except subprocess.TimeoutExpired:
                    pass
            require(process.returncode==0 and log.stat().st_size<=budget,'WILL offline AVC decoding failed')
        finally:
            if process.poll() is None:
                process.kill()
    return log.read_bytes()


def frames(decoder,path,log,check,expected):
    args=('-v','error','-nostdin','-xerror','-err_detect','explode','-protocol_whitelist','file','-f','mov',
          '-copyts','-threads','3','-i',path,'-map','0:v:0','-an','-fps_mode','passthrough','-enc_time_base:v','demux',
          '-pix_fmt','yuv420p','-c:v','rawvideo','-threads:v','1','-f','framehash','-hash','sha256','-')
    raw=frame_trace(decoder,args,log,check)
    require(b'#dimensions 0: 1920x1080' in raw and b'#tb 0: 1/60000' in raw,'WILL decoded frame geometry or timescale changed')
    rows=[tuple(value.strip() for value in line.split(b',')) for line in raw.splitlines() if not line.startswith(b'#')]
    require(len(rows)==expected and all(len(row)==6 and row[4]==b'3110400' and len(row[5])==64 for row in rows),
            'WILL decoded video frame count or layout changed')
    return rows


def verify(base,candidate,donor,raw,facts,tools,room,check):
    decoder,inspector=tools
    stock,old=probe(inspector,base,room/'stock.packets',check)
    encoding,uploaded=probe(inspector,donor,room/'donor.packets',check)
    first,stop=facts['frames']
    require(set(stock)=={0,1} and set(encoding)=={0} and stock[0]['codec_name']==encoding[0]['codec_name']=='h264'
            and stock[1]['codec_name']=='aac' and all(lane.get('time_base')=='1/60000'
              and (lane.get('width'),lane.get('height'),lane.get('pix_fmt'))==(1920,1080,'yuv420p')
              for lane in (stock[0],encoding[0])),
            'WILL donor is not a compact AVC 1080p group for the stock decoder')
    copied,pts=rebuild(raw,candidate,donor.read_bytes(),old,uploaded[0],(first,stop),check)
    final,new=probe(inspector,candidate,room/'prepared.packets',check)
    fields=('width','height','time_base','codec_name','codec_tag_string','extradata_hash','duration_ts')
    require(set(final)==set(stock) and all(stock[i].get(field)==final[i].get(field) for i in stock for field in fields),
            'WILL reconstructed codecs, durations or parameter-set configuration changed')

    def relevant(records):
        return [{key:value for key,value in item.items() if key!='pos'} for item in records]

    require(len(old[1])==facts['aac'] and relevant(old[1])==relevant(new[1])
            and relevant(old[0][:first])==relevant(new[0][:first])
            and relevant(old[0][stop:])==relevant(new[0][stop:])
            and [row['pts'] for row in new[0][first:stop]]==pts
            and [(row['dts'],row['duration'],row['flags']) for row in old[0]]
            ==[(row['dts'],row['duration'],row['flags']) for row in new[0]],
            'WILL changed an AAC or protected video packet or native packet clocks')
    prior=frames(decoder,base,room/'stock.frames',check,facts['pictures'])
    after=frames(decoder,candidate,room/'prepared.frames',check,facts['pictures'])
    require(prior[:first]==after[:first] and prior[stop:]==after[stop:]
            and [row[:3] for row in prior]==[row[:3] for row in after]
            and Counter(row[3] for row in prior)==Counter(row[3] for row in after)
            and prior[first:stop]!=after[first:stop], 'WILL donor changed unapproved decoded pixels or presentation timing')
    return copied


def linked_stock_ranges(original, followup):
    linked = []
    for intermediary, recipient, width in followup:
        for stock, mapped, extent in original:
            first = max(intermediary, mapped)
            stop = min(intermediary + width, mapped + extent)
            if first < stop:
                linked.append((stock + first - mapped, recipient + first - intermediary, stop - first))
    require(bool(linked), 'WILL composed stock-copy ranges are empty')
    return linked


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    selected=selections(plan,extras,lambda:profile)
    if not selected:
        yield outputs,extras
        return
    baseline={row['name']:row for row in outputs}
    result={}
    with TemporaryDirectory(dir=scratch,prefix='sn-will-caption-release-') as folder,trusted_tools(check) as tools:
        root=Path(folder)
        movies = defaultdict(list)
        for slot,(upload,facts) in selected.items():
            movies[facts.get('movie',slot)].append((upload,facts))
        for movie, windows in movies.items():
            previous = originals[PATH+movie]
            old = baseline.get(PATH+movie,{})
            copied = None
            evidence = {key: old.get(key) for key in ("size", "sha256")}
            for index,(upload,facts) in enumerate(sorted(windows,key=lambda item:item[1]['frames'][0])):
                expected = {'size':facts['size'],'sha256':facts['sha256']}
                require({key:old.get(key) for key in expected}==expected,
                        'Prepared WILL AVC would overwrite a changed native export','conflict')
                room = root / movie / str(index)
                room.mkdir(parents=True)
                donor,edited = room/'donor.mp4',room/'prepared.mp4'
                checked_copy(upload['source'],donor,{key:upload[key] for key in ('size','sha256')},DONOR_CAP,check)
                with open_readonly(previous.parent,previous.name,prevent_changes=True,writable_parents=True) as source:
                    prior = hash_stream(source,CAP,check)
                    require(prior==evidence,
                            'WILL captured movie or qualified intermediate changed','source_changed')
                    source.seek(0)
                    mapping = verify(previous,edited,donor,source.read(prior['size']),facts,tools,room,check)
                copied = mapping if copied is None else linked_stock_ranges(copied,mapping)
                with edited.open('rb') as output:
                    evidence = hash_stream(output,CAP,check)
                previous = edited
            result[PATH+movie] = dict(old,**evidence,path=previous,will_caption_stock_copy_ranges=copied)
        used={row['path'] for row,_ in selected.values()}
        yield [result.get(row['name'],row) for row in outputs],[row for row in extras if row['path'] not in used]


@contextmanager
def after(previous,profile,plan,originals,scratch,check):
    with previous as (outputs,extras),prepare(profile,plan,outputs,originals,extras,scratch,check) as result:
        yield result
