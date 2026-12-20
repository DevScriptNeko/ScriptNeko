# SPDX-License-Identifier: GPL-3.0-only
"""Rebuild explicitly selected VP8 groups in the witnessed legacy Tokyo Dark WebM layout."""

from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from struct import Struct
from tempfile import TemporaryDirectory

from scriptneko.game_assets.contracts import GameAssetError

from . import trails_vp9_ebml as ebml, trails_vp9_splice as splice
from .game_patch_tokyo_babel_mpeg import checked_copy, trace, trusted_tools


FAMILY = 'profile_tokyo_dark_combined'
VERSION = '1.8.0'
IDS = {(f'{FAMILY}:{lang}-windows-credit-video-v9',VERSION) for lang in ('en','ja')} | {('profile_tokyo_dark_combined:en-windows-three-vp8-and-shared-save-slot-labels', '1.9.0'), ('profile_tokyo_dark_combined:en-windows-short-sign-png', '1.10.0'), ('profile_tokyo_dark_combined:en-windows-audited-short-png-previews', '1.11.0')}
FOLDER = 'scriptneko-tokyo-dark-captions'
TABLE = 'tokyo_dark_webm_slots.json'
TABLE_SHA = '349d7141d87aed7e1e2a730430df5a2c49b7a7b4634804d0f1bbf3693e6fb5d9'
IVF = Struct('<4sHH4sHHIIII')
FRAME = Struct('<IQ')


def require(condition,message,code='invalid'):
    if not condition:
        raise GameAssetError(code,message)


def catalogue():
    raw = Path(__file__).with_name(TABLE).read_bytes()
    require(sha256(raw).hexdigest()==TABLE_SHA,'The Tokyo Dark legacy slots are not the qualified catalogue')
    return json.loads(raw)['slots']


def select(plan, extras, profile_lookup):
    candidates = {row['name']:row for row in plan['files'] if row['path']==row['name']}
    selected = {}
    catalog = None
    for upload in extras:
        folder,_,name = upload['path'].partition('/')
        if folder.casefold()!=FOLDER:
            continue
        catalog = catalogue() if catalog is None else catalog
        name = name.removesuffix('.ivf')+'.webm' if name.endswith('.ivf') else ''
        require(folder==FOLDER and name in catalog and name not in selected,'Unknown or repeated Tokyo Dark prepared VP8')
        clip = catalog[name]
        profile = profile_lookup()
        original = candidates.get(clip['destination'],{})
        require((profile['profile_id'],profile['version']) in IDS
                and (original.get('sha256'),original.get('size'))==(clip['sha256'],clip['stock_bytes'])
                and any(row['name']==clip['destination'] and row['archive']['codec_id']=='resource_loose_raster:single-file'
                        for row in profile['sources']),
                'Capture the matching Tokyo Dark original WebM with the optional movie profile','lineage')
        require(IVF.size+FRAME.size<upload['size']<=clip['prepared_bytes_limit'],
                'The prepared Tokyo Dark VP8 exceeds its approved packet size','limit')
        selected[name] = upload
    return selected


def ivf(payload,clip):
    start,stop = clip['windows']
    count = stop-start
    require(IVF.size+FRAME.size<len(payload)<=clip['prepared_bytes_limit'],'Prepared VP8 payload size differs')
    magic,version,cursor,codec,width,height,rate,scale,packets,reserved = IVF.unpack_from(payload)
    require((magic,version,cursor,codec,[width,height],packets,reserved)==(
             b'DKIF',0,IVF.size,b'VP80',clip['dimensions'],count,0)
            and scale>0 and rate==scale*clip['cadence'],'Prepared VP8 cadence, geometry or group size differs')
    output = []
    for index in range(count):
        require(cursor+FRAME.size<=len(payload),'Truncated prepared VP8 packet header')
        size,time = FRAME.unpack_from(payload,cursor)
        cursor += FRAME.size
        body = payload[cursor:cursor+size]
        require(3<=size<=8*1024**2 and len(body)==size and time==index and body[0]&16,
                'Invalid, invisible or retimed prepared VP8 frame')
        require(bool(body[0]&1)==(index!=0),'The prepared VP8 group has a different sync pattern')
        if not index:
            require(body[3:6]==b'\x9d\x01\x2a' and len(body)>=10
                    and int.from_bytes(body[6:8],'little')&0x3fff==width
                    and int.from_bytes(body[8:10],'little')&0x3fff==height,
                    'Invalid prepared VP8 key picture')
        output.append(body)
        cursor += size
    require(cursor==len(payload),'Unexpected trailing prepared VP8 data')
    return output


def cue_points(data, section):
    for row in splice.qualified_children(data,section,(0xbb,)):
        timestamp, pos = splice.qualified_children(data,row,(0xb3,0xb7))
        track, cluster = splice.qualified_children(data,pos,(0xf7,0xf1))
        require((timestamp.code,pos.code,track.code,cluster.code)==(0xb3,0xb7,0xf7,0xf1)
                and ebml.unsigned(data,track)==1,'Unexpected legacy Tokyo Dark CuePoint layout')
        yield ebml.unsigned(data,timestamp), cluster


def container(data,clip):
    header, segment = ebml.elements(data,0,len(data))
    require((header.code,segment.code)==(0x1a45dfa3,splice.SEGMENT),'Invalid legacy Tokyo Dark WebM header')
    children = splice.qualified_children(data,segment,(splice.SEEK_HEAD,0xec,0x1549a966,0x1654ae6b,splice.CLUSTER,splice.CUES))
    tracks, = [row for row in children if row.code==0x1654ae6b]
    require(sha256(data[header.start:header.end]).hexdigest()==clip['exact_header_sha256']
            and sha256(data[tracks.start:tracks.end]).hexdigest()==clip['exact_tracks_sha256'],
            'The native Tokyo Dark format or track descriptors changed')
    by_position = {row.start-segment.body:row for row in children}
    cue, = [row for row in children if row.code==splice.CUES]
    seek, = [row for row in children if row.code==splice.SEEK_HEAD]
    for item in splice.qualified_children(data,seek,(0x4dbb,)):
        kind,address = splice.qualified_children(data,item,(0x53ab,0x53ac))
        require((kind.code,address.code)==(0x53ab,0x53ac)
                and by_position[ebml.unsigned(data,address)].code==ebml.unsigned(data,kind),
                'A native Tokyo Dark seek entry does not resolve')
    observed = []
    for timestamp,address in cue_points(data,cue):
        cluster = by_position[ebml.unsigned(data,address)]
        clock = next(ebml.elements(data,cluster.body,cluster.end))
        require(cluster.code==splice.CLUSTER and clock.code==0xe7,'A native Tokyo Dark cue cluster does not resolve')
        count = 0
        for block in ebml.blocks(data,cluster):
            track,time = ebml.vint(data,block.body,block.end)
            if block.code==0xa3 and track==1 and data[time+2]&128:
                count += ebml.unsigned(data,clock)+int.from_bytes(data[time:time+2],'big',signed=True)==timestamp
        require(count==1,'A native Tokyo Dark cue did not identify its sole key picture')
        observed.append(timestamp)
    require(observed==clip['decoded_cue_times'],'The original Tokyo Dark cue clocks changed')
    return segment,children


def rebuild(data, donor, clip, output):
    segment, children = container(data,clip)
    selected = {int(row['pos']):(row,body) for row,body in zip(clip['packet_records'],donor,strict=True)}
    require(len(selected)==len(donor),'Duplicate prepared Tokyo Dark packet position')
    reencoded, placements, types, checked = {}, {}, {}, set()
    size = 0
    for section in children:
        offset = section.start-segment.body
        placements[offset] = splice.Placement(size)
        types[offset] = section.code
        if section.code==splice.CLUSTER and any(section.body<=point<section.end for point in selected):
            raw,_,known = splice.rebuilt_cluster(data,section,selected)
            reencoded[section.start] = raw
            checked.update(known)
            size += len(raw)
        else:
            size += section.end-section.start
    require(checked==selected.keys(),'One or more Tokyo Dark VP8 packets have no exact native carrier')
    output.write(data[:segment.size_start])
    output.write(ebml.size_bytes(size,segment.body-segment.size_start))
    copies = [(0,0,segment.size_start)]
    for section in children:
        start = output.tell()
        if section.start in reencoded:
            output.write(reencoded[section.start])
        elif section.code==splice.SEEK_HEAD:
            output.write(splice.rebuilt_seek_head(data,section,placements,types))
        elif section.code==splice.CUES:
            raw = bytearray(data[section.start:section.end])
            for _,address in cue_points(data,section):
                prior = ebml.unsigned(data,address)
                require(types[prior]==splice.CLUSTER,'Cue destination lost its cluster')
                ebml.overwrite_unsigned(raw,section.start,address,placements[prior].segment_position)
            output.write(raw)
        else:
            output.write(data[section.start:section.end])
            copies.append((section.start,start,section.end-section.start))
    require(output.tell()==segment.body+size,'The native Tokyo Dark EBML segment length differs')
    return tuple(copies)


def frame_hashes(decoder, path, output, count, check):
    args = ('-v','error','-nostdin','-err_detect','explode','-xerror','-protocol_whitelist','file','-f','webm',
            '-threads','2','-copyts','-i',path,'-map','0:v:0','-an','-fps_mode','passthrough',
            '-enc_time_base:v','demux','-threads:v','1','-f','framehash','-hash','sha256','-')
    receipt = trace(decoder,args,output,check,maximum=1024**2)
    rows = [tuple(part.strip() for part in line.split(b',')) for line in receipt.splitlines() if not line.startswith(b'#')]
    require(len(rows)==count and all(len(row)==6 and len(row[-1])==64 for row in rows),
            'The approved Tokyo Dark picture count or hash report differs')
    return rows


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, check):
    selected = select(plan,extras,lambda:profile)
    if not selected:
        yield outputs,extras
        return
    by_name = {row['name']:row for row in outputs}
    slots = catalogue()
    updates = {}
    with TemporaryDirectory(dir=scratch,prefix='sn-tokyo-dark-legacy-webm-') as folder, trusted_tools(check) as (decoder,_):
        room = Path(folder)
        for index,(name,upload) in enumerate(sorted(selected.items())):
            check()
            clip = slots[name]
            destination = clip['destination']
            baseline = by_name.get(destination,{})
            expected = dict(sha256=clip['sha256'],size=clip['stock_bytes'])
            require(all(baseline.get(key)==value for key,value in expected.items()),
                    'The prepared Tokyo Dark group would overwrite an existing native edit','conflict')
            original, prepared, rebuild_path = (room/f'{index}-{name}{suffix}' for suffix in ('-base.webm','-donor.ivf','-rebuild.webm'))
            checked_copy(originals[destination],original,expected,clip['stock_bytes'],check,code='source_changed')
            new_info = {key:upload[key] for key in ('sha256','size')}
            checked_copy(upload['source'],prepared,new_info,clip['prepared_bytes_limit'],check,code='upload_changed')
            try:
                stock = original.read_bytes()
                authored = ivf(prepared.read_bytes(),clip)
                with rebuild_path.open('xb') as output:
                    copied = rebuild(stock,authored,clip,output)
                merged = rebuild_path.read_bytes()
                container(merged,clip)
            except (ValueError,IndexError,KeyError,OverflowError) as problem:
                raise GameAssetError('invalid','Legacy Tokyo Dark packet tables or prepared group differ') from problem
            before = frame_hashes(decoder,original,room/f'{index}-before.txt',clip['expected_frames'],check)
            after = frame_hashes(decoder,rebuild_path,room/f'{index}-after.txt',clip['expected_frames'],check)
            first,stop = clip['windows']
            require(all(a[:-1]==b[:-1] for a,b in zip(before,after,strict=True))
                    and before[:first]==after[:first] and before[stop:]==after[stop:]
                    and before[first:stop]!=after[first:stop],
                    'A prepared Tokyo Dark VP8 changed timing or frames outside the qualified group')
            updates[destination] = dict(baseline,path=rebuild_path,size=len(merged),sha256=sha256(merged).hexdigest(),
                                        tokyo_dark_stock_ranges=copied)
        consumed = {row['path'] for row in selected.values()}
        yield [updates.get(row['name'],row) for row in outputs], [row for row in extras if row['path'] not in consumed]


@contextmanager
def after(previous,profile,plan,originals,scratch,check):
    with previous as (outputs,extras), prepare(profile,plan,outputs,originals,extras,scratch,check) as result:
        yield result
