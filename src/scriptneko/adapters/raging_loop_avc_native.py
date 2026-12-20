# SPDX-License-Identifier: GPL-3.0-only
"""Streaming AVC carrier assembly for the pinned Raging Loop closed picture groups."""

from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
import json
from struct import Struct, pack, unpack_from

from .dacapo3r_variable_mp4 import avc_sample
from .game_patch_tokyo_babel_mpeg import require, trace


CHUNK = 1024**2
TICK = 1001
SHAPE = (1280, 720, '1/30000', 'yuv420p')
HEADER = Struct('>I4s')
CLIP_EXTRA = 16 * CHUNK
CONTAINERS = {b'moov', b'trak', b'mdia', b'minf', b'stbl'}
PROTECTED = {b'sinf', b'senc', b'saiz', b'saio', b'pssh', b'schm', b'tenc'}
MUTATING_TABLES = {b'stco', b'co64', b'stsz', b'ctts', b'sdtp'}


@dataclass(frozen=True)
class Atom:
    name: bytes
    start: int
    size: int
    header: int

    @property
    def body(self):
        return self.start + self.header

    @property
    def end(self):
        return self.start + self.size


def read_at(stream, offset, size):
    stream.seek(offset)
    payload = stream.read(size)
    require(len(payload) == size, 'Truncated Raging Loop AVC carrier')
    return payload


def layout(stream):
    stop = stream.seek(0, 2)
    cursor = 0
    records = []
    allowed = {b'ftyp', b'wide', b'skip', b'free', b'moov', b'mdat', b'uuid'}
    while cursor < stop:
        size, name = HEADER.unpack(read_at(stream, cursor, 8))
        header = 16 if size == 1 else 8
        if header == 16:
            size = int.from_bytes(read_at(stream, cursor + 8, 8), 'big')
        require(name in allowed and header <= size <= stop-cursor and len(records) < 16
                and (name != b'uuid' or size >= header+16), 'Unsupported Raging Loop MP4 top atom')
        records.append(Atom(name, cursor, size, header))
        cursor += size
    require(records and records[0].name == b'ftyp'
            and all(sum(row.name == name for row in records) == 1 for name in (b'ftyp',b'moov',b'mdat')),
            'Expected one exact Raging Loop file type, index and media extent')
    return records


def boxes(raw):
    cursor = 0
    while cursor < len(raw):
        require(cursor + 8 <= len(raw), 'Truncated Raging Loop MP4 metadata atom')
        size, kind = HEADER.unpack_from(raw, cursor)
        require(8 <= size <= len(raw)-cursor, 'Invalid Raging Loop MP4 metadata atom')
        yield kind, raw[cursor+8:cursor+size]
        cursor += size


def box(kind, body):
    return pack('>I4s',len(body)+8,kind) + body


def unique(raw, kind):
    matches = [body for name,body in boxes(raw) if name == kind]
    require(len(matches) == 1, 'Missing or repeated Raging Loop MP4 metadata')
    return matches[0]


def table(raw, width):
    require(len(raw) >= 8 and raw[:4] == bytes(4), 'Unsupported Raging Loop table version')
    count = int.from_bytes(raw[4:8], 'big')
    require(0 < count <= 25_000 and len(raw) == 8 + width*count, 'Unqualified Raging Loop table extent')
    return count


def nals(packet):
    position = 0
    units = []
    while position < len(packet):
        require(position + 5 <= len(packet) and len(units) < 64, 'Truncated or excessive AVC access unit')
        size = int.from_bytes(packet[position:position+4], 'big')
        stop = position + 4 + size
        require(size > 0 and stop <= len(packet) and packet[position+4] < 128, 'Invalid AVC NAL boundary')
        units.append(packet[position+4:stop])
        position = stop
    return units


def golomb(unit, start, count):
    raw = unit[1:64].replace(b'\0\0\3', b'\0\0')
    bits = ''.join(f'{value:08b}' for value in raw)
    values = []
    for _ in range(count):
        one = bits.find('1', start)
        width = one-start
        require(0 <= width <= 20 and one+width < len(bits), 'Unqualified prepared AVC syntax element')
        values.append(int(bits[one:one+width+1],2)-1)
        start = one+width+1
    return tuple(values)


def dependency(units):
    refs = {unit[0] >> 5 for unit in units if unit[0]&31 in (1,5)}
    require(len(refs) == 1, 'Ambiguous Raging Loop AVC picture dependency')
    return 8 if refs == {0} else 0


def authored_samples(donor, packets, parameter):
    with donor.open('rb') as source:
        carrier, = [row for row in layout(source) if row.name == b'mdat']
        entries, flags = [], []
        for index, row in enumerate(packets):
            begin, length = (int(row[key]) for key in ('pos','size'))
            require(0 < length <= 2*CHUNK and carrier.body <= begin <= begin+length <= carrier.end,
                    'Prepared Raging Loop packet escapes its bounded donor carrier')
            stock = read_at(source,begin,length)
            require(row['data_hash'] == 'SHA256:'+sha256(stock).hexdigest(), 'Prepared Raging Loop packet bytes changed')
            units = [unit for unit in nals(stock) if unit[0]&31 != 6]
            raw = b''.join(pack('>I',len(unit))+unit for unit in units)
            avc_sample(raw,index == 0)
            if index == 0:
                require(golomb(units[0],24,1) == (parameter,) and golomb(units[1],0,2) == (parameter,parameter),
                        'Prepared Raging Loop parameter sets overlap the original decoder state')
            require(all(golomb(unit,0,3)[2] == parameter for unit in units if unit[0]&31 in (1,5)),
                    'Prepared Raging Loop slices reference a foreign parameter set')
            entries.append(raw)
            flags.append(dependency(units))
    return entries, bytes(flags)


def walk_index(raw, change):
    handlers = []
    def walk(parent, body, handler=None):
        if parent == b'trak':
            control = unique(unique(body,b'mdia'),b'hdlr')
            require(len(control) >= 12, 'Invalid Raging Loop track handler')
            handler = control[8:12]
            handlers.append(handler)
        require(parent not in PROTECTED, 'Protected Raging Loop movie metadata is outside scope')
        if parent in CONTAINERS:
            return box(parent,b''.join(walk(kind,value,handler) for kind,value in boxes(body)))
        return box(parent,change(handler,parent,body))
    data = b''.join(walk(kind,value) for kind,value in boxes(raw))
    require(handlers == [b'vide',b'soun'], 'Raging Loop expects exactly one AVC and one AAC track')
    return data


def compositions(raw, video, bounds, offsets, prior_flags, fresh_flags, has_sdtp):
    first,stop = bounds
    changed = set()
    def revise(handler, kind, body):
        if handler != b'vide' or kind not in (b'ctts',b'sdtp'):
            return body
        require(kind not in changed, 'Repeated Raging Loop composition or dependency table')
        changed.add(kind)
        if kind == b'sdtp':
            require(has_sdtp and len(body) == len(video)+4 and body[:4] == bytes(4)
                    and set(body[4:]) <= {0,8} and body[first+4:stop+4] == prior_flags,
                    'Stock Raging Loop picture dependencies differ')
            return body[:first+4]+fresh_flags+body[stop+4:]
        count = table(body,8)
        decoded = []
        for index in range(count):
            times,tick = unpack_from('>II',body,8+index*8)
            require(0 < times <= len(video)-len(decoded), 'Raging Loop composition table exceeds the picture count')
            decoded.extend((tick,)*times)
        require(decoded == [row['pts']-row['dts'] for row in video] and min(offsets) >= 0,
                'Raging Loop clock table no longer matches the verified picture index')
        decoded[first:stop] = offsets
        runs = [(sum(1 for _ in repeat),tick) for tick,repeat in groupby(decoded)]
        return pack('>II',0,len(runs))+b''.join(pack('>II',count,tick) for count,tick in runs)
    output = walk_index(raw,revise)
    require(changed == ({b'ctts',b'sdtp'} if has_sdtp else {b'ctts'}),
            'Missing Raging Loop composition or dependency table')
    return output


def relocate(raw, anchors, shift, prior, extra):
    seen = set()
    def revise(handler,kind,body):
        if kind in (b'stco',b'co64'):
            visible = (handler,'offset')
            require(visible not in seen, 'Repeated Raging Loop chunk-offset table')
            seen.add(visible)
            width,code = (4,'I') if kind == b'stco' else (8,'Q')
            count = table(body,width)
            old = unpack_from(f'>{count}{code}',body,8)
            require(all(pos in anchors for pos in old), 'Raging Loop chunk points outside its native track')
            return body[:8]+pack(f'>{count}{code}',*(shift(pos) for pos in old))
        if handler == b'vide' and kind == b'stsz':
            visible = (handler,'size')
            require(visible not in seen and len(body) == 12+4*len(prior)
                    and body[:12] == pack('>III',0,0,len(prior))
                    and unpack_from(f'>{len(prior)}I',body,12) == tuple(prior),
                    'Raging Loop video sample table changed')
            seen.add(visible)
            return body[:12]+pack(f'>{len(extra)}I',*extra)
        return body
    output = walk_index(raw,revise)
    require(seen == {(b'vide','size'),(b'vide','offset'),(b'soun','offset')},
            'Missing Raging Loop video sizes or chunk offsets')
    return output


def leaves(raw):
    def visit(body,path=()):
        for index,(kind,payload) in enumerate(boxes(body)):
            location = (*path,(kind,index))
            require(kind not in PROTECTED, 'Protected Raging Loop movie metadata is outside scope')
            if kind in CONTAINERS:
                yield from visit(payload,location)
            else:
                yield location, sha256(payload).hexdigest()
    return dict(visit(raw))


def rebuild(source, output, tracks, donor_rows, replacements, replacement_flags, bounds, check, *, tick=TICK, native_baseline=False):
    first,stop = bounds
    video = tracks[0]
    clock = sorted(row['pts'] for row in video[first:stop])
    mapped = [clock[row['pts']//tick] for row in donor_rows]
    offsets = [time-row['dts'] for time,row in zip(mapped,video[first:stop],strict=True)]
    original_sizes = [int(row['size']) for row in video]
    new_sizes = original_sizes.copy()
    new_sizes[first:stop] = list(map(len,replacements))
    anchors = {int(row['pos']) for rows in tracks.values() for row in rows}
    spans = []
    with output.open('xb') as target:
        atoms = layout(source)
        index, = [atom for atom in atoms if atom.name == b'moov']
        data, = [atom for atom in atoms if atom.name == b'mdat']
        require(index.header == 8 and index.size <= 2*CHUNK,'Raging Loop index exceeds its supported layout')
        moov = read_at(source,index.body,index.size-index.header)
        has_sdtp = any(path[-1][0] == b'sdtp' for path in leaves(moov))
        starts,ends,steps,prior_flags = [],[],[0],bytearray()
        for order,row in enumerate(video[first:stop]):
            begin,size = int(row['pos']),int(row['size'])
            end = begin+size
            require((ends[-1] if ends else data.body) <= begin < end <= data.end and size <= 2*CHUNK,
                    'Raging Loop edited stock packets overlap or escape media')
            packet = read_at(source,begin,size)
            units = nals(packet)
            require(row['data_hash'] == 'SHA256:'+sha256(packet).hexdigest()
                    and (any(unit[0]&31 == 5 for unit in units)) == (order == 0),
                    'Raging Loop captured key picture or stock packet changed')
            if has_sdtp:
                prior_flags.append(dependency(units))
            starts.append(begin)
            ends.append(end)
            steps.append(steps[-1]+len(replacements[order])-size)
        boundary = video[stop]
        key = read_at(source,int(boundary['pos']),int(boundary['size']))
        require(any(unit[0]&31 == 5 for unit in nals(key)), 'Following Raging Loop picture is not an IDR')
        if native_baseline:
            require(not has_sdtp and not any(offsets)
                    and all(row['pts']==row['dts'] for row in video)
                    and all(path[-1][0]!=b'ctts' for path in leaves(moov)),
                    'The original Baseline movie must keep identical decode and display clocks')
            composed = moov
        else:
            composed = compositions(moov,video,bounds,offsets,prior_flags,replacement_flags,has_sdtp)
        index_delta = len(composed)-len(moov)
        require(abs(index_delta)<CHUNK and abs(steps[-1])<CLIP_EXTRA,'Raging Loop prepared carrier grew too large')
        media_delta = index_delta if index.start<data.start else 0

        def shift(offset):
            prior = bisect_right(ends,offset)
            require(data.body <= offset < data.end and (prior == len(starts) or offset <= starts[prior]),
                    'Raging Loop chunk escapes its unedited packet boundary')
            return offset+media_delta+steps[prior]

        rewritten = relocate(composed,anchors,shift,original_sizes,new_sizes)
        require(len(rewritten)==len(composed),'Raging Loop sample offset tables moved the index size')

        def copy(begin,end):
            if begin < end:
                spans.append((begin,target.tell(),end-begin))
                for offset in range(begin,end,CHUNK):
                    check()
                    target.write(read_at(source,offset,min(CHUNK,end-offset)))

        for atom in atoms:
            if atom.name == b'moov':
                target.write(box(b'moov',rewritten))
            elif atom.name == b'mdat':
                size = atom.size+steps[-1]
                target.write(pack('>I4s',size,b'mdat') if atom.header == 8 else pack('>I4sQ',1,b'mdat',size))
                cursor = atom.body
                for start,end,value in zip(starts,ends,replacements,strict=True):
                    copy(cursor,start)
                    target.write(value)
                    cursor = end
                copy(cursor,atom.end)
            else:
                copy(atom.start,atom.end)
        require(target.tell()==atoms[-1].end+index_delta+steps[-1],'Raging Loop rebuilt media length differs')
    positions = [row[1] for row in spans]
    for row in (*tracks[1],*video[:first],*video[stop:]):
        origin,size = int(row['pos']),int(row['size'])
        revised = shift(origin)
        position = bisect_right(positions,revised)-1
        require(position >= 0,'Raging Loop protected packet has no stock-copy range')
        before,after,count = spans[position]
        require(revised-after == origin-before and 0 <= revised-after <= count-size,
                'Raging Loop rebuild changed a protected native packet extent')
    return tuple(spans),mapped


def probe(tool,path,log,check):
    args = ('-v','error','-protocol_whitelist','file','-f','mov','-show_streams','-show_packets',
            '-show_data_hash','sha256','-of','json',path)
    result = json.loads(trace(tool,args,log,check,maximum=24*CHUNK))
    packets = defaultdict(list)
    for row in result['packets']:
        packets[row['stream_index']].append(row)
    return {lane['index']:lane for lane in result['streams']},packets


def picture_hashes(tool,path,log,check,count,expected_shape=SHAPE):
    args = ('-v','error','-nostdin','-xerror','-err_detect','explode','-protocol_whitelist','file','-f','mov',
            '-copyts','-threads','3','-i',path,'-map','0:v:0','-an','-fps_mode','passthrough','-enc_time_base:v','demux',
            '-pix_fmt','yuv420p','-c:v','rawvideo','-threads:v','1','-f','framehash','-hash','sha256','-')
    report = trace(tool,args,log,check,maximum=2*CHUNK)
    rows = [tuple(part.strip() for part in line.split(b',')) for line in report.splitlines() if not line.startswith(b'#')]
    width,height,time_base,_pix_fmt = expected_shape
    dimensions = f'#dimensions 0: {width}x{height}'.encode()
    time = f'#tb 0: {time_base}'.encode()
    frame_bytes = str(width*height*3//2).encode()
    require(len(rows)==count and dimensions in report and time in report
            and all(len(row)==6 and row[4]==frame_bytes and len(row[5])==64 for row in rows),
            'Raging Loop decoded picture count, layout or timescale changed')
    return rows


def metadata(path):
    with path.open('rb') as stream:
        atoms = layout(stream)
        index, = [atom for atom in atoms if atom.name == b'moov']
        require(index.header==8 and index.size<=2*CHUNK,'Raging Loop index exceeds its supported layout')
        static = []
        for atom in atoms:
            if atom.name not in (b'moov',b'mdat'):
                require(atom.size<=2*CHUNK,'Raging Loop ancillary MP4 atom exceeds its scope')
                static.append((atom.name,sha256(read_at(stream,atom.start,atom.size)).digest()))
        return [(row.name,row.header) for row in atoms],static,leaves(read_at(stream,index.body,index.size-index.header))


def shape(lane):
    return tuple(lane[key] for key in ('width','height','time_base','pix_fmt'))


def different(row, ignored):
    return {k:v for k,v in row.items() if k not in ignored}


def verify(source_file, source, donor, output, slot, tools, room, check, *, baseline_shape=None):
    decoder,inspector=tools
    expected_shape = SHAPE if baseline_shape is None else baseline_shape
    codec,level,tick = ('Main',41,TICK) if baseline_shape is None else ('Constrained Baseline',40,3003)
    streams,stock=probe(inspector,source_file,room/'stock-packets',check)
    encoding,uploaded=probe(inspector,donor,room/'donor-packets',check)
    require(set(streams)=={0,1} and set(encoding)=={0} and set(uploaded)=={0} and set(stock)=={0,1}
            and shape(streams[0])==shape(encoding[0])==expected_shape
            and all(lane['codec_name']=='h264' and lane['profile']==codec and lane['level']==level
                    and lane['codec_tag_string']=='avc1' and lane['nal_length_size']=='4' for lane in (streams[0],encoding[0]))
            and streams[1]['codec_name']=='aac' and streams[1]['codec_tag_string']=='mp4a',
            'Prepared Raging Loop group must be a single bounded 720p AVC track')
    first,stop=slot['window']
    video=stock[0]
    require(len(video)==slot['pictures'] and len(stock[1])==slot['aac'] and stop<len(video)
            and len(uploaded[0])==stop-first
            and [row['flags'].startswith('K') for row in video[first:stop+1]]==[True]+[False]*(stop-first-1)+[True]
            and [row['flags'].startswith('K') for row in uploaded[0]]==[True]+[False]*(stop-first-1),
            'Prepared Raging Loop movie does not match one closed stock group')
    pts=[row['pts'] for row in video]
    expect=sorted(pts[first:stop])
    require(sorted(row['pts'] for row in uploaded[0])==list(range(0,(stop-first)*tick,tick))
            and all(row['duration']==tick for row in uploaded[0])
            and expect==list(range(expect[0],expect[0]+(stop-first)*tick,tick))
            and max(pts[:first])<expect[0]<=expect[-1]<min(pts[stop:]), 'Raging Loop group or destination clocks changed')
    replacements,flags=authored_samples(donor,uploaded[0],slot['parameter_id'])
    spans,clocks=rebuild(source,output,stock,uploaded[0],replacements,flags,(first,stop),check,
                        tick=tick,native_baseline=baseline_shape is not None)
    final,new=probe(inspector,output,room/'output-packets',check)
    derived={'bit_rate','max_bit_rate','has_b_frames'}
    require(set(final)==set(streams) and all(different(final[i],derived)==different(streams[i],derived) for i in streams)
            and len(new[0])==len(video) and len(new[1])==len(stock[1]),'Raging Loop descriptor or stream count changed')
    require(all(different(a,{'pos'})==different(b,{'pos'}) for a,b in zip(stock[1],new[1],strict=True)),
            'Raging Loop AAC data or clocks changed')
    for index,(before,after) in enumerate(zip(video,new[0],strict=True)):
        within=first<=index<stop
        excluded={'pos','size','pts','pts_time','data_hash'} if within else {'pos'}
        require(different(before,excluded)==different(after,excluded)
                and (not within or after['pts']==clocks[index-first]),'Unqualified Raging Loop packet change')
    shape_before,static,index_before=metadata(source_file)
    shape_after,retained,index_after=metadata(output)
    require(shape_before==shape_after and static==retained and index_before.keys()==index_after.keys()
            and {path[-1][0] for path in index_before if index_before[path]!=index_after[path]} <= MUTATING_TABLES,
            'Raging Loop MP4 metadata or native index structure changed')
    before=picture_hashes(decoder,source_file,room/'stock-frames',check,len(video),expected_shape)
    after=picture_hashes(decoder,output,room/'output-frames',check,len(video),expected_shape)
    require(before[:first]==after[:first] and before[stop:]==after[stop:] and before[first:stop]!=after[first:stop]
            and [row[:3] for row in before]==[row[:3] for row in after]
            and Counter(row[3] for row in before)==Counter(row[3] for row in after),
            'Raging Loop prepared group changed protected display pictures or clocks')
    return spans

