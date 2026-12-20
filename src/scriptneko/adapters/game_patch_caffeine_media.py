# SPDX-License-Identifier: GPL-3.0-only
"""Admit three exact prepared Caffeine movie paths into the native RPA."""

from contextlib import ExitStack,contextmanager
from hashlib import sha256
import json
from pathlib import Path
from shutil import disk_usage
from struct import Struct,pack,unpack
from tempfile import TemporaryDirectory

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from .game_patch_cinderella_compact import checked_copy
from .game_patch_sona_media import capture,require,trusted_tools
from .game_patch_webm import INFO,SEGMENT,elements,floating,raw,unsigned


ARCHIVE = 'game/video.rpa'
MEMBER = 'images/animation/kikai.webm'
ARCHIVE_PIN = '6ce584ccc8fbdccb176df866f17407d20c6a47ba1b165360a1362e025ccb0e37'
ARCHIVE_SIZE = 402_934_127
MOVIE_PIN = '1cbddc3e76a7f3191712018ecc34c4d5bbf5f8c6bfd17d0c8be202fd1eb86852'
MOVIE_SIZE = 1_486_451
SCRIPT_PIN = 'e9e5fd79eedd31072276c6597f412b350b7a9171808cd6584782b6f91c06c026'
ENTRY = 'vn_renpy_container:rpa3-py2'
CFG = {'variant':'rpa-3.0-python2-single-segment-v1'}
LIMIT = 160*1024
HEADER = Struct('<4sHH4sHHIIII')
FRAME = Struct('<IQ')
PICTURE = (1920,1080)
LAST = 171


def read_ivf(path):
    blob = path.read_bytes()
    require(HEADER.size+FRAME.size<len(blob)<=8*1024**2,'Caffeine stock IVF exceeds its tested bound')
    magic,version,offset,codec,width,height,rate,scale,count,reserved = HEADER.unpack_from(blob)
    require((magic,version,offset,codec,width,height,count,reserved)==
            (b'DKIF',0,HEADER.size,b'VP80',*PICTURE,LAST+1,0) and 1<=scale<=rate<=1_000_000,
            'Caffeine stock IVF header differs')
    frames = []
    for _ in range(count):
        require(offset+FRAME.size<=len(blob),'Truncated Caffeine stock IVF packet header')
        size,pts = FRAME.unpack_from(blob,offset)
        offset += FRAME.size
        require(3<=size<=8*1024**2 and offset+size<=len(blob),'Caffeine stock IVF packet exceeds the stream')
        payload = blob[offset:offset+size]
        require(payload[0]&0x10 and (not frames or frames[-1][0]<pts),'Caffeine stock IVF packet layout differs')
        frames.append((pts,payload))
        offset += size
    require(offset==len(blob),'Unexpected data after the final Caffeine stock packet')
    return blob[:HEADER.size],frames


def duration(path,check):
    check()
    try:
        with path.open('rb') as stream:
            size = path.stat().st_size
            segment, = (row for row in elements(stream,0,size,4) if row.key==SEGMENT)
            info, = (row for row in elements(stream,segment.data_start,segment.end,128) if row.key==INFO)
            info_fields = {row.key:row for row in elements(stream,info.data_start,info.end,16)}
            require(len(info_fields)<=16 and 0x4489 in info_fields
                    and (0x2ad7b1 not in info_fields or unsigned(stream,info_fields[0x2ad7b1])==1_000_000),
                    'Caffeine native WebM summary clock differs')
            item = info_fields[0x4489]
            return item.data_start,len(raw(stream,item)),floating(stream,item),0xbf in info_fields
    except (ValueError,KeyError):
        require(False,'Cannot read the exact Caffeine native WebM timing summary')


def restore_webm_summary_duration(original,output, *, expected_muxer_difference_ms,check):
    _,_,original_duration,_ = duration(original,check)
    offset,size,current,crc = duration(output,check)
    require(not crc and current-original_duration==expected_muxer_difference_ms,
            'Caffeine video remux summary is outside the qualified change')
    with output.open('r+b') as target:
        target.seek(offset)
        target.write(pack('>f' if size==4 else '>d',original_duration))
    require(duration(output,check)[2]==original_duration,'Could not retain the exact Caffeine stock duration')


def donor_packet(raw):
    require(HEADER.size + FRAME.size + 10 < len(raw) <= LIMIT, "Caffeine donor exceeds its IVF extent")
    magic, version, start, fourcc, width, height, rate, scale, count, reserved = HEADER.unpack_from(raw)
    require((magic, version, start, fourcc, width, height, count, reserved) ==
            (b"DKIF", 0, HEADER.size, b"VP80", *PICTURE, 1, 0)
            and 1 <= scale <= rate <= 1_000_000, "Expected a single stock-geometry VP8 picture in IVF")
    size, _ = FRAME.unpack_from(raw, start)
    frame = raw[start + FRAME.size:]
    tag = int.from_bytes(frame[:3], "little")
    require(size == len(frame) and tag & 1 == 0 and tag & 16 and tag >> 1 & 7 <= 3
            and 0 < tag >> 5 < len(frame) - 10 and frame[3:6] == b"\x9d\x01\x2a"
            and unpack("<HH", frame[6:10]) == PICTURE, "Expected an independently decodable native VP8 keyframe")
    return frame


def remux(source, donor, room, check, ffmpeg, ffprobe):
    stock, combined, out = (room / name for name in ("stock.ivf", "combined.ivf", "prepared.webm"))
    args = ("-nostdin", "-v", "error", "-xerror", "-copyts", "-protocol_whitelist", "file")
    capture(ffmpeg, (*args, "-f", "webm", "-i", source, "-map", "0:v:0", "-c", "copy", "-an", "-f", "ivf", stock), room, check)
    header, frames = read_ivf(stock)
    require(len(frames) == LAST + 1 and frames[-1][1] != donor, "Unexpected Caffeine picture scope")
    with combined.open("xb") as stream:
        stream.write(header)
        for n, (pts, payload) in enumerate(frames):
            body = donor if n == LAST else payload
            stream.write(FRAME.pack(len(body), pts) + body)
    capture(ffmpeg, (*args, "-f", "ivf", "-i", combined, "-protocol_whitelist", "file", "-f", "webm", "-i", source,
                    "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "1", "-c", "copy",
                    "-avoid_negative_ts", "disabled", "-write_crc32", "0", out), room, check)

    def inspect(path):
        fields = ("stream=index,codec_name,profile,width,height,pix_fmt,time_base,channels,sample_rate,extradata_hash"
                  ":packet=stream_index,pts,dts,duration,size,flags,data_hash,side_data_list:format=duration")
        return json.loads(capture(ffprobe, ("-v", "error", "-protocol_whitelist", "file", "-f", "webm",
                                            "-show_data_hash", "sha256", "-show_entries", fields, "-of", "json", path), room, check))

    prior, changed = inspect(source), inspect(out)
    require(prior["streams"] == changed["streams"], "Caffeine video or audio decoder headers changed")
    for track in (0, 1):
        a = [row for row in prior["packets"] if row["stream_index"] == track]
        b = [row for row in changed["packets"] if row["stream_index"] == track]
        if track == 0:
            require(len(a) == len(b) == LAST + 1 and a[:-1] == b[:-1] and (a[-1]["pts"], a[-1]["dts"], a[-1]["duration"])
                    == (b[-1]["pts"], b[-1]["dts"], b[-1]["duration"]) and "K" in b[-1]["flags"]
                    and b[-1]["data_hash"].split(":")[-1].lower() == sha256(donor).hexdigest(),
                    "Caffeine encoded pictures or timing changed beyond the final picture")
        else:
            require(len(a) == len(b) == 370 and a == b, "Caffeine Vorbis packets changed")
    delta = round((float(changed["format"]["duration"]) - float(prior["format"]["duration"])) * 1000)
    require(delta in (0, 15), "Unexpected Caffeine timing summary")
    if delta:
        restore_webm_summary_duration(source, out, expected_muxer_difference_ms=delta,check=check)
    require(inspect(out)["format"] == prior["format"], "Caffeine original duration was not preserved")
    capture(ffmpeg, ("-nostdin", "-v", "error", "-xerror", "-err_detect", "explode", "-protocol_whitelist", "file",
                    "-f", "webm", "-threads", "4", "-i", out, "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-"), room, check)
    return out


PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-three-qualified-native-films','1.6.0')
PREFIX = 'scriptneko-caffeine'
COLOR = 'images/animation/siphon-2/1.webm'
MASK = 'images/animation/siphon-2/1_mask.webm'
OPUS = 'images/animation/caffeine/Start_fire.webm'
PATHS = {'kikai-final.ivf':MEMBER,'paired-color.webm':COLOR,'side-mask-opus.webm':OPUS}
MEMBERS = {
    MEMBER:(MOVIE_SIZE,MOVIE_PIN),
    COLOR:(98356,'cc430f494438e50e14ea1f7770f7c397546e4656bbad5c5c4864845f1c6da862'),
    MASK:(124679,'772771850f81415542c196aefece45227521b025a11643561d4554c2d0ff89f2'),
    OPUS:(643686,'5c38e58217249a9ac60d673be4b2e68f9c00b55c82ffa49868248b7ef1395b26'),
}
MAX_UPLOAD = 16*1024**2


def chosen_files(plan,extras):
    rows = [row for row in extras if row['path'].split('/')[0].casefold()==PREFIX]
    if not rows:
        return {}
    allowed={f'{PREFIX}/{name}':member for name,member in PATHS.items()}
    require(len({row['path'] for row in rows})==len(rows) and all(row['path'] in allowed for row in rows),
            'Select an exact Caffeine prepared media path','conflict')
    pins={row['name']:(row['size'],row['sha256']) for row in plan['files'] if row['name']==row['path']}
    require(pins.get(ARCHIVE)==(ARCHIVE_SIZE,ARCHIVE_PIN) and pins.get('game/scripts.rpa',(None,None))[1]==SCRIPT_PIN,
            'The prepared Caffeine films require the exact selected installed video and scripts','lineage')
    require(all(0<row['size']<=MAX_UPLOAD for row in rows),'Prepared Caffeine media exceeds the upload bound','limit')
    return {allowed[row['path']]:row for row in rows}


def describe(probe,path,room,check):
    entries = ('stream=index,codec_name,profile,width,height,pix_fmt,r_frame_rate,time_base,channels,sample_rate,extradata_hash'
               ':packet=stream_index,pts,dts,duration,size,data_hash,flags,side_data_list:format=duration')
    return json.loads(capture(probe,('-v','error','-protocol_whitelist','file','-f','webm','-show_data_hash','sha256',
                                    '-show_entries',entries,'-of','json',path),room,check))


def decoded(tool,path,room,check,*,mask=False):
    prefix=('-nostdin','-v','error','-xerror','-err_detect','explode','-copyts','-protocol_whitelist','file',
            '-f','webm','-threads','4','-i',path,'-map','0:v:0')
    crop=('-vf','crop=1920:1080:1920:0') if mask else ()
    raw=capture(tool,(*prefix,*crop,'-fps_mode','passthrough','-enc_time_base:v','1/1000','-c:v','rawvideo',
                      '-pix_fmt','yuv420p','-threads:v','1','-f','framehash','-hash','sha256','-'),room,check)
    require(b'#tb 0: 1/1000' in raw,'Unsupported Caffeine native video time base')
    return [tuple(field.strip() for field in row.split(b',')) for row in raw.splitlines() if row and not row.startswith(b'#')]


def prepared_visual(name,stock,change,decoder,probe,room,check):
    before,after=(describe(probe,path,room,check) for path in (stock,change))
    side = name==OPUS
    streams,built=before['streams'],after['streams']
    require(len(streams)==len(built)==(2 if side else 1),'Caffeine prepared video stream layout changed')
    source,dest=streams[0],built[0]
    fixed=('index','width','height','pix_fmt','r_frame_rate','time_base')
    require(all(source[key]==dest[key] for key in fixed)
            and source['codec_name']=='vp8' and dest['codec_name']==('vp9' if side else 'vp8')
            and (not side or dest['profile']=='Profile 0') and before['format']==after['format'],
            'Prepared Caffeine video changed the admitted stream geometry, codec or duration')
    stock_video=[row for row in before['packets'] if row['stream_index']==0]
    new_video=[row for row in after['packets'] if row['stream_index']==0]
    expect=113 if side else 16
    require(len(stock_video)==len(new_video)==expect
            and all(tuple(x[k] for k in ('pts','dts','duration'))==tuple(y[k] for k in ('pts','dts','duration'))
                    for x,y in zip(stock_video,new_video,strict=True)),'Caffeine prepared video packet timing differs')
    contained=[decoded(decoder,path,room,check) for path in (stock,change)]
    require(all(len(rows)==expect for rows in contained)
            and all(x[:-1]==y[:-1] for x,y in zip(*contained,strict=True)) and contained[0]!=contained[1],
            'Prepared Caffeine media changed timing or had no decoded edit')
    if side:
        require(source['width']==3840 and source['height']==1080 and source['pix_fmt']=='yuv420p'
                and len(streams)==2 and streams[1]==built[1] and streams[1]['codec_name']=='opus',
                'Caffeine side-mask or audio metadata differs')
        audio=[[row for row in clip['packets'] if row['stream_index']==1] for clip in (before,after)]
        require(len(audio[0])==168 and audio[0]==audio[1],'Caffeine original Opus frames, delay or padding changed')
        require(decoded(decoder,stock,room,check,mask=True)==decoded(decoder,change,room,check,mask=True),
                'Prepared Caffeine side-by-side alpha pixels changed')


def extract(codec,stream,index,selected,room,check):
    paths = {}
    for number,member in enumerate(index.members):
        if member.name not in selected:
            continue
        size,pin=MEMBERS[member.name]
        require(member.size==size,'Caffeine native member size changed')
        path=room/f'stock-{number}.webm'
        with path.open('xb') as output:
            codec.read_member(stream,index,member.key,output,CFG)
        with path.open('rb') as original:
            require(hash_stream(original,size,check)=={'size':size,'sha256':pin},'Caffeine native movie bytes changed')
        paths[member.name]=(path,member.key)
    require(paths.keys()==selected,'A qualified Caffeine native member is unavailable')
    return paths


@contextmanager
def prepare(runtime,profile,plan,outputs,originals,extras,scratch,check):
    chosen=chosen_files(plan,extras)
    if not chosen:
        yield outputs,extras
        return
    require((canonical_profile_id(profile['profile_id']),profile['version'])==PROFILE,'Select the exact Caffeine media recipe','lineage')
    candidates=[row for row in outputs if row['name']==ARCHIVE]
    require(len(candidates)==1,'The captured Caffeine video archive is unavailable','lineage')
    carrier,=candidates
    require((carrier['size'],carrier['sha256'])==(ARCHIVE_SIZE,ARCHIVE_PIN),'Caffeine captured video changed','conflict')
    require(disk_usage(scratch).free>=2*1024**3,'Insufficient space for Caffeine film validation','limit')
    stock=Path(originals[ARCHIVE])
    with TemporaryDirectory(dir=scratch,prefix='sn-caffeine-media-') as folder,ExitStack() as stack:
        room=Path(folder)
        decoder,probe=stack.enter_context(trusted_tools(check))
        provider=stack.enter_context(runtime.plugins.operation('vn_renpy_container',invocation=_scope()))
        codec=provider.archive_codecs[ENTRY]
        source=stack.enter_context(open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True))
        require(hash_stream(source,ARCHIVE_SIZE,check)=={'size':ARCHIVE_SIZE,'sha256':ARCHIVE_PIN},
                'Original Caffeine video archive differs','source_changed')
        source.seek(0)
        index=codec.inspect(source,CFG)
        require(len(index.members)==598,'Caffeine native movie index differs')
        required=set(chosen)|({MASK} if COLOR in chosen else set())
        captures=extract(codec,source,index,required,room,check)
        replacements={}
        for number,(name,row) in enumerate(chosen.items()):
            native,member_key=captures[name]
            target=room/(f'prepared-{number}.'+('ivf' if name==MEMBER else 'webm'))
            checked_copy(row['source'],target,{key:row[key] for key in ('size','sha256')},MAX_UPLOAD,check,code='upload_changed')
            if name==MEMBER:
                target=remux(native,donor_packet(target.read_bytes()),room,check,decoder,probe)
            else:
                prepared_visual(name,native,target,decoder,probe,room,check)
            replacements[member_key]=stack.enter_context(target.open('rb'))
        rebuilt=room/'video.rpa'
        with rebuilt.open('xb') as out:
            codec.rebuild(source,index,replacements,out,CFG)
        with rebuilt.open('rb') as out:
            fresh=codec.inspect(out,CFG)
            require([(item.key,item.name) for item in index.members]==[(item.key,item.name) for item in fresh.members],
                    'Caffeine rebuilt native archive index changed')
            out.seek(0)
            metadata=hash_stream(out,512*1024**2,check)
        known={id(row) for row in chosen.values()}
        yield [dict(row,path=rebuilt,**metadata) if row['name']==ARCHIVE else row for row in outputs],[
            row for row in extras if id(row) not in known]


@contextmanager
def after_nosleep(previous,runtime,profile,plan,outputs,originals,extras,scratch,check):
    with previous(profile,plan,outputs,originals,extras,scratch,check) as (native,remaining):
        with prepare(runtime,profile,plan,native,originals,remaining,scratch,check) as result:
            yield result


# Caffeine 1.6 continues to use its original selector and release path.
from . import caffeine_opaque_vp8 as _opaque
from . import game_patch_caffeine_side_masks as _side_masks
import sys as _sys

legacy_chosen_files = chosen_files
_legacy_prepare = prepare


def chosen_files(plan,extras,*,profile_lookup=None):
    legacy = legacy_chosen_files(plan,extras)
    next_profile = _side_masks.chosen_files(_sys.modules[__name__],plan,extras,profile_lookup=profile_lookup)
    opaque = _opaque.chosen_files(plan, extras, profile_lookup=profile_lookup)
    require(not (legacy.keys() & next_profile.keys() or (legacy.keys() | next_profile.keys()) & opaque.keys()),
            'Two prepared uploads target the same Caffeine movie','conflict')
    return legacy | next_profile | opaque


@contextmanager
def prepare(runtime,profile,plan,outputs,originals,extras,scratch,check):
    team = _side_masks if (canonical_profile_id(profile.get('profile_id')),profile.get('version')) in _side_masks.PROFILES else None
    if team is None:
        require(not any(_side_masks.is_prepared_path(row['path']) for row in extras),
                'Select the exact Caffeine 1.7 media recipe','lineage')
        prepared = _legacy_prepare(runtime,profile,plan,outputs,originals,extras,scratch,check)
    else:
        prepared = team.prepare(_sys.modules[__name__],runtime,profile,plan,outputs,originals,extras,scratch,check)
    with prepared as (native, remaining):
        with _opaque.prepare(runtime, profile, plan, native, originals, remaining, scratch, check) as result:
            yield result


from . import caffeine_kikai_wordmark as _kikai

_without_kikai_select = chosen_files
_without_kikai_prepare = prepare


def chosen_files(plan, extras, *, profile_lookup=None):
    old = _without_kikai_select(plan, extras, profile_lookup=profile_lookup)
    new = _kikai.selection(plan, extras, profile_lookup)
    require(old.keys().isdisjoint(new), 'Two prepared uploads target Kikai', 'conflict')
    return old | new


@contextmanager
def prepare(runtime, profile, plan, outputs, originals, extras, scratch, check):
    with _without_kikai_prepare(runtime, profile, plan, outputs, originals, extras, scratch, check) as (native, left):
        with _kikai.prepare(runtime, profile, plan, native, originals, left, scratch, check) as result:
            yield result
