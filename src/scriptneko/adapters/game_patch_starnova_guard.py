# SPDX-License-Identifier: GPL-3.0-only
"""Bounded pinned local decoding for five exact Starnova Matroska movies."""
from contextlib import ExitStack, contextmanager
import json
from os import environ
from pathlib import Path
import subprocess
from time import monotonic

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from scriptneko.adapters.game_patch_webm import EBML, SEGMENT, elements, fields, raw


DECODER_ENV = 'SCRIPTNEKO_STARNOVA_TRUSTED_FFMPEG'
TOOLS = {'ffmpeg.exe':'1a65d5b0b10d8d9a81d2824a3538046a40ed3607c906b335a166add87613f705',
         'ffprobe.exe':'54b944d6095c4588d7548424d7acd5118390a9d4f01b1c92f841547fc9a7429c'}
CASES = {'movies/ED_720.webm': ('vp8', 'vorbis', 7754, 18312, '258.469000'), 'movies/OP_1080.webm': ('vp8', 'vorbis', 3121, 5703, '104.088000'), 'movies/ED_1080.webm': ('vp8', 'vorbis', 7754, 18312, '258.469000'), 'movies/sp_logo_reveal.webm': ('vp8', 'vorbis', 179, 308, '6.003000'), 'movies/OP_720.webm': ('vp8', 'vorbis', 3121, 5728, '104.088000')}
FRAME_BYTES = {'movies/ED_720.webm': 1382400, 'movies/OP_1080.webm': 3110400, 'movies/ED_1080.webm': 3110400, 'movies/sp_logo_reveal.webm': 1382400, 'movies/OP_720.webm': 1382400}


def require(condition, message, code='invalid'):
    if not condition:
        raise GameAssetError(code,message)


@contextmanager
def trusted_tools(check):
    path = Path(environ.get(DECODER_ENV,''))
    require(path.is_absolute() and path.name.casefold() == 'ffmpeg.exe',
            'Configure the pinned optional Starnova media tools','decoder_unavailable')
    with ExitStack() as stack:
        for name,pin in TOOLS.items():
            try:
                source = stack.enter_context(open_readonly(path.parent,name,prevent_changes=True))
                actual = hash_stream(source,128*1024**2,check)
            except (OSError,ValueError) as error:
                if isinstance(error,GameAssetError) and error.code in {'cancelled','shutdown'}:
                    raise
                raise GameAssetError('decoder_unavailable','Cannot lease Starnova media tools') from error
            require(actual['sha256'] == pin,'Configured Starnova media tools differ from the approved files',
                    'decoder_unavailable')
        yield path,path.with_name('ffprobe.exe')


def capture(tool, arguments, room, check, *, seconds=300, maximum=12*1024**2):
    output = room/'starnova-bounded-decoder-output.bin'
    with output.open('w+b') as sink:
        try:
            process = subprocess.Popen([str(tool),*map(str,arguments)],cwd=tool.parent,
                stdin=subprocess.DEVNULL,stdout=sink,stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except OSError as error:
            raise GameAssetError('decoder_unavailable','Cannot launch Starnova media tools') from error
        with process:
            deadline = monotonic()+seconds
            try:
                while True:
                    check()
                    require(output.stat().st_size <= maximum and monotonic() <= deadline,
                            'Starnova media verification exceeded its bounded work','decoder_timeout')
                    try:
                        status = process.wait(timeout=.25)
                    except subprocess.TimeoutExpired:
                        continue
                    require(status == 0,'Starnova native movie decoding failed')
                    break
            finally:
                if process.poll() is None:
                    process.kill()
        sink.seek(0)
        result = sink.read(maximum+1)
        require(len(result) <= maximum,'Starnova media tool exceeded its output bound','limit')
        return result


def matroska(path):
    """Reject unknown extents, external/reference material and foreign doctypes."""
    try:
        with path.open('rb') as source:
            header,segment = elements(source,0,path.stat().st_size,2)
            require((header.key,segment.key) == (EBML,SEGMENT),'Expected one finite Matroska segment')
            info = fields(source,header,{0x4286,0x42F7,0x42F2,0x42F3,0x4282,0x4287,0x4285})
            require(raw(source,info[0x4282],8) == b'webm','Expected native Matroska document type')
            counts = {}
            # A valid all-intra ending can have one cluster per video frame
            # (up to 8,902 here), plus finite metadata. Keep a strict bound
            # while admitting the independently tested native candidates.
            for item in elements(source,segment.data_start,segment.end,10000):
                require(item.key in {0x114D9B74,0x1549A966,0x1654AE6B,0x1F43B675,0x1C53BB6B,0x1254C367,0xEC},
                        'Unexpected attachments, chapters or Matroska segment element')
                counts[item.key] = counts.get(item.key,0)+1
            require(all(counts.get(key) == 1 for key in (0x1549A966,0x1654AE6B)) and counts.get(0x1F43B675,0)>0,
                    'Missing or repeated Matroska movie metadata')
    except (OSError,ValueError) as error:
        if isinstance(error,GameAssetError):
            raise
        raise GameAssetError('invalid','Unsupported finite native Matroska layout') from error


def probe(path, room, tools, check, selection, *, maximum=12*1024**2):
    command = ['-v','error','-protocol_whitelist','file','-f','matroska','-show_data_hash','sha256','-of','json']
    try:
        return json.loads(capture(tools[1],[*command,*selection,path],room,check,maximum=maximum))
    except (ValueError,RecursionError) as error:
        raise GameAssetError('invalid','Invalid Starnova media tool metadata') from error


def tags(row):
    return {name.lower():value for name,value in row.get('tags',{}).items()
            if name.lower() not in {'encoder','duration'} and value and (name.lower(),value)!=('language','und')}


def identity(row, keys):
    return {key:row[key] for key in keys if key in row}


def decoded(path, room, tools, check, expected_frame_bytes):
    output = capture(tools[0],['-nostdin','-v','error','-xerror','-err_detect','explode','-copyts',
        '-protocol_whitelist','file','-f','matroska','-threads','4','-i',path,'-map','0:v:0',
        '-fps_mode','passthrough','-enc_time_base:v','1/1000','-c:v','rawvideo','-threads:v','1',
        '-f','framehash','-hash','sha256','-'],room,check,seconds=450,maximum=2*1024**2)
    require(b'#tb 0: 1/1000' in output,'Unexpected native frame clock unit')
    frames = []
    for line in output.splitlines():
        if line.startswith(b'#'):
            continue
        parts = [part.strip() for part in line.split(b',')]
        require(len(parts)==6 and parts[0]==b'0' and parts[4]==str(expected_frame_bytes).encode('ascii'),
                'Unexpected Starnova decoded frame geometry')
        frames.append((parts[1:4],parts[5]))
    require(0<len(frames)<=9000,'Decoded native frame count exceeds its bound','limit')
    return frames


def validate(original, prepared, member, room, check, tools):
    require(member in CASES,'Unsupported native movie member')
    video,audio,video_count,audio_count,duration = CASES[member]
    matroska(original)
    matroska(prepared)
    descriptions = [probe(path,room,tools,check,['-show_streams','-show_format','-show_chapters'],maximum=128*1024)
                    for path in (original,prepared)]
    source,candidate = descriptions
    require(source.get('chapters') == candidate.get('chapters') == [],'Native movie chapters changed')
    format_keys = ('format_name','start_time','duration','nb_streams','nb_programs')
    require(identity(source['format'],format_keys) == identity(candidate['format'],format_keys)
            and source['format']['duration']==duration,'Native movie duration, streams or start time changed')
    require(tags(source['format']) == tags(candidate['format']),'Native movie global metadata changed')
    require(len(source['streams'])==len(candidate['streams'])==2
            and [row['codec_name'] for row in source['streams']]==[video,audio],
            'Unexpected native Starnova codecs or streams')
    for old,new in zip(source['streams'],candidate['streams'],strict=True):
        controls = ('index','codec_type','codec_name','time_base','start_pts','disposition')
        own = (('width','height','pix_fmt','sample_aspect_ratio','color_range','color_space','color_transfer','color_primaries')
               if old['codec_type']=='video' else ('channels','sample_rate','channel_layout','extradata_size','extradata_hash'))
        require(identity(old,controls+own)==identity(new,controls+own) and tags(old)==tags(new),
                'Native codec geometry, audio headers, clocks, language or stream metadata changed')
    for selector,count in (('v:0',video_count),('a:0',audio_count)):
        keys = 'packet=pts,dts,duration'+(',flags,data_hash,size' if selector=='a:0' else '')
        keys += ':packet_side_data=side_data_type,skip_samples,discard_padding,skip_reason,discard_reason'
        before,after = [probe(path,room,tools,check,['-select_streams',selector,'-show_entries',keys]).get('packets',[])
                        for path in (original,prepared)]
        require(len(before)==len(after)==count and before==after,
                'Native encoded audio bytes, packet clocks or trimming changed')
    before,after = [decoded(path,room,tools,check,FRAME_BYTES[member]) for path in (original,prepared)]
    require(len(before)==len(after)==video_count and [row[0] for row in before]==[row[0] for row in after],
            'Native decoded frame timing changed')
    require(any(old[1]!=new[1] for old,new in zip(before,after,strict=True)),
            'Prepared native movie has no decoded picture change')
    return {'member':member,'decoded_frames':video_count,'original_audio_packets_exact':audio_count,
            'decoded_frame_clocks_exact':True,'native_semantic_metadata_exact':True,
            'picture_changes_allowed_for_entire_clip':True}
