# SPDX-License-Identifier: GPL-3.0-only
"""Bounded verification for stock Caffeine VP8 side masks and prepared VP9 clips."""

from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
import re
from stat import S_ISREG


MAX_STOCK_BYTES = 16*1024**2
MAX_PREPARED_BYTES = 128*1024**2
MAX_AREA = 16_000_000
MAX_DECODED_PIXELS = 3_500_000_000
MAX_FRAMES = 512
MAX_OPUS = 4096
LANES = ('picture','y','u','v')
HASH = re.compile(rb'[a-f0-9]{64}')


class SideMaskError(ValueError):
    """A safe reason for a prepared clip failing the media contract."""


def require(value, reason):
    if not value:
        raise SideMaskError(reason)


@dataclass(frozen=True)
class SourceSpec:
    sha256: str
    width: int
    height: int
    frames: int
    audio_packets: int

    def __post_init__(self):
        require(type(self.sha256) is str and re.fullmatch('[a-f0-9]{64}',self.sha256) is not None,
                'Invalid pinned stock fingerprint')
        require(type(self.width) is int and type(self.height) is int and 4<=self.width<=8192 and 4<=self.height<=4320
                and self.width*self.height<=MAX_AREA,'Unsupported pinned stock geometry')
        require(type(self.frames) is int and 1<=self.frames<=MAX_FRAMES
                and self.width*self.height*self.frames<=MAX_DECODED_PIXELS,'Unsupported pinned stock frame budget')
        require(type(self.audio_packets) is int and 0<=self.audio_packets<=MAX_OPUS,'Unsupported pinned stock audio budget')


def plane_bounds(spec):
    width,height = spec.width,spec.height
    half = width//2
    # If half is odd, its first chroma sample also covers the final colour
    # luma column. Protect that shared sample instead of rounding it away.
    chroma_width,chroma_height = (width+1)//2,(height+1)//2
    return ((width,height,half),(chroma_width,chroma_height,half//2),(chroma_width,chroma_height,half//2))


def hash_file(path, limit, check):
    info = path.stat()
    require(S_ISREG(info.st_mode) and not path.is_symlink() and 0<info.st_size<=limit,'Media file exceeds its byte bound')
    with path.open('rb') as source:
        digest = sha256()
        total = 0
        while block := source.read(1024*1024):
            check()
            total += len(block)
            require(total<=info.st_size,'Media file size changed during verification')
            digest.update(block)
    require(total==info.st_size,'Media file size changed during verification')
    return digest.hexdigest()


def parsed_frames(raw,spec):
    plane = plane_bounds(spec)
    sizes = (sum(w*h for w,h,_ in plane),*((w-x)*h for w,h,x in plane))
    groups = [[] for _ in LANES]
    clocks = set()
    for line in raw.splitlines():
        if line.startswith(b'#tb '):
            idx,value = line[4:].split(b':',1)
            require(value.strip()==b'1/1000' and idx in (b'0',b'1',b'2',b'3') and idx not in clocks,
                    'Decoded plane used an unexpected time base')
            clocks.add(idx)
        elif line and not line.startswith(b'#'):
            cells = [part.strip() for part in line.split(b',')]
            require(len(cells)==6 and all(re.fullmatch(rb'-?[0-9]{1,12}',c) for c in cells[:5])
                    and HASH.fullmatch(cells[5]),'Malformed decoded frame fingerprint')
            track,dts,pts,duration,size = map(int,cells[:5])
            require(0<=track<len(LANES) and len(groups[track])<spec.frames and size==sizes[track],
                    'Decoded plane extent or frame budget differs')
            timeline = groups[track]
            require(not timeline or timeline[-1][1]<pts,'Decoded plane timestamps are not increasing')
            timeline.append((dts,pts,duration,cells[5].decode('ascii')))
    require(len(clocks)==len(LANES) and all(len(rows)==spec.frames for rows in groups),
            'Decoded plane frame count differs')
    require(all(tuple(row[:3] for row in group)==tuple(row[:3] for row in groups[0]) for group in groups[1:]),
            'Decoded plane clocks differ within a frame')
    return tuple(tuple(rows) for rows in groups)


def frame_hashes(tool,path,room,spec,capture,check):
    crops = ';'.join(f'[{name}]crop={w-x}:{h}:{x}:0:exact=1[{name}right]'
                     for name,(w,h,x) in zip(LANES[1:],plane_bounds(spec),strict=True))
    graph = '[0:v:0]split[whole][planes];[planes]extractplanes=y+u+v[y][u][v];'+crops
    maps = tuple(value for label in ('whole','yright','uright','vright') for value in ('-map',f'[{label}]'))
    try:
        raw = capture(tool,('-nostdin','-v','error','-xerror','-err_detect','explode','-copyts',
            '-max_alloc',64*1024**2,'-protocol_whitelist','file','-f','webm','-max_pixels',MAX_AREA,
            '-threads',4,'-i',path,'-filter_complex_threads',2,'-filter_complex',graph,*maps,'-an','-sn','-dn',
            '-fps_mode','passthrough','-enc_time_base:v','1/1000','-c:v','rawvideo','-threads:v',1,
            '-pix_fmt:v:0','yuv420p','-pix_fmt:v:1','gray','-pix_fmt:v:2','gray','-pix_fmt:v:3','gray',
            '-f','framehash','-hash','sha256','-'),room,check,seconds=150,limit=512*1024)
        return parsed_frames(raw,spec)
    except (TypeError,KeyError,IndexError,UnicodeError) as exc:
        raise SideMaskError('Malformed decoded frame fingerprints') from exc


def describe(probe,path,room,capture,check):
    entries = ('stream=index,codec_name,profile,width,height,pix_fmt,r_frame_rate,time_base,channels,sample_rate,extradata_hash'
               ':packet=stream_index,pts,dts,duration,size,data_hash,flags,side_data_list:format=duration')
    raw = capture(probe,('-v','error','-max_alloc',64*1024**2,'-protocol_whitelist','file','-f','webm',
        '-show_data_hash','sha256','-show_entries',entries,'-of','json',path),room,check,seconds=45,limit=3*1024**2)
    try:
        return json.loads(raw)
    except (ValueError,UnicodeError,RecursionError) as exc:
        raise SideMaskError('Cannot parse bounded Caffeine timing data') from exc


def stream_facts(metadata,spec,codec):
    streams,packets,format_info = (metadata[name] for name in ('streams','packets','format'))
    has_audio = spec.audio_packets>0
    require(type(streams) is list and len(streams)==1+has_audio and type(packets) is list
            and len(packets)==spec.frames+spec.audio_packets,'Unexpected WebM stream or packet count')
    video,*sound = streams
    require((video['index'],video['codec_name'],video['width'],video['height'],video['pix_fmt'],video['time_base'])
            ==(0,codec,spec.width,spec.height,'yuv420p','1/1000')
            and (codec!='vp9' or video['profile']=='Profile 0'),'Unexpected Caffeine source or prepared picture format')
    visual = tuple(tuple(row.get(key) for key in ('pts','dts','duration')) for row in packets if row['stream_index']==0)
    require(len(visual)==spec.frames,'Unexpected video packet count')
    audio = tuple(row for row in packets if row['stream_index']==1)
    require(len(audio)==spec.audio_packets,'Unexpected audio packet count')
    if has_audio:
        require(sound[0]['index']==1 and sound[0]['codec_name']=='opus' and sound[0]['extradata_hash']
                and all(row.get('data_hash','').startswith('SHA256:') for row in audio),'Unexpected Opus headers or packet hashes')
    return video['r_frame_rate'],format_info['duration'],visual,sound,audio


def verify(stock, prepared, spec, *, decoder,probe,room,capture,check):
    require(type(spec) is SourceSpec and stock!=prepared,'Expected distinct media and an exact source specification')
    stock_pin = hash_file(stock,MAX_STOCK_BYTES,check)
    candidate_pin = hash_file(prepared,MAX_PREPARED_BYTES,check)
    require(stock_pin==spec.sha256,'The pinned stock WebM bytes changed')
    require(candidate_pin!=stock_pin,'Prepared media has no edit')
    try:
        before = stream_facts(describe(probe,stock,room,capture,check),spec,'vp8')
        after = stream_facts(describe(probe,prepared,room,capture,check),spec,'vp9')
    except (TypeError,KeyError,IndexError) as exc:
        raise SideMaskError('Missing bounded Caffeine WebM metadata') from exc
    require(before[:3]==after[:3],'Prepared media changed packet clocks or the WebM summary duration')
    require(before[3:]==after[3:],'Prepared media changed Opus packets or track headers')
    original = frame_hashes(decoder,stock,room,spec,capture,check)
    changed = frame_hashes(decoder,prepared,room,spec,capture,check)
    require(tuple(row[:3] for row in original[0])==tuple(row[:3] for row in changed[0]),
            'Prepared media changed decoded frame clocks')
    for name,a,b in zip(LANES[1:],original[1:],changed[1:],strict=True):
        require(a==b,f'Protected right {name.upper()} plane changed')
    differing = [i for i,(a,b) in enumerate(zip(original[0],changed[0],strict=True)) if a[-1]!=b[-1]]
    require(differing,'Prepared media has no decoded colour edit')
    require(hash_file(stock,MAX_STOCK_BYTES,check)==stock_pin and
            hash_file(prepared,MAX_PREPARED_BYTES,check)==candidate_pin,'Media changed during verification')
    return {'stock_sha256':stock_pin,'prepared_sha256':candidate_pin,'frames':spec.frames,
            'audio_packets_byte_equivalent':spec.audio_packets,'duration':before[1],
            'picture_edit_frames':differing,'protected_plane_sha256':{
                name:sha256(''.join(row[-1] for row in lane).encode('ascii')).hexdigest()
                for name,lane in zip(LANES[1:],original[1:],strict=True)}}
