# SPDX-License-Identifier: GPL-3.0-only
"""Apply one prepared final VP8 picture to the exact Slay English Cabin movie."""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from struct import Struct, unpack_from
from tempfile import TemporaryDirectory

from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from . import trails_vp9_ebml as ebml, trails_vp9_splice as splice
from .game_patch_cinderella_compact import checked_copy
from .game_patch_tokyo_babel_mpeg import trace, trusted_tools
from .trails_vp9_media import require


FAMILY = 'profile_slay_princess_localization'
BASE = (FAMILY+':windows-english-rpyc-raster-v1-wide-atlas','1.1.0')
PROFILE = (FAMILY+':windows-english-enter-cabin-final-picture','1.2.0')
OPAQUE_PROFILE = ('profile_slay_princess_localization:windows-english-opaque-final-pictures', '1.3.0')
UI_PROFILE = ('profile_slay_princess_localization:windows-english-direct-styled-ui', '1.4.0')
POLISH_UI_PROFILE = ('profile_slay_princess_localization:windows-polish-native-ui-and-named-story', '1.5.0')
POLISH_GALLERY_PROFILE = ('profile_slay_princess_localization:windows-polish-native-ui-and-gallery-hints', '1.6.0')
SLAY_VIRTUAL_GALLERY_PROFILE = ('profile_slay_princess_localization:windows-polish-gallery-local-fallbacks', '1.7.0')
FONT_PROFILE = ('profile_slay_princess_localization:windows-polish-gallery-local-fallbacks-and-prepared-fonts', '1.8.0')
RPA = 'game/archive.rpa'
STOCK_SIZE = 7537682380
STOCK_SHA = '0697de664df90da6bbb0eef80c5a2c349212751e33b816eec569bc4a839a0ef3'
MEMBER = 'images/_animations/cutscenes/Enter Cabin_1.webm'
MOVIE_SIZE = 5713173
MOVIE_SHA = '6321235e4eef8d541d528e4f286293e10fc27038180ad9d823c6101652cd9d94'
ARCHIVE_CODEC = ('vn_renpy_container:rpa3','1.0.1')
ARCHIVE_CONFIG = {'variant':'rpa-3.0-single-segment-data-v1'}
PREFIX = 'scriptneko-slay-cabin'
UPLOAD = PREFIX+'/final-picture.ivf'
MAX_DONOR = 2*1024**2
MARGIN = 32*1024**2
FRAME_COUNT = 210
OPUS_COUNT = 349
RATE = (30000,1001)
GEOMETRY = (1920,1080)
HEADER_BYTES = len(b'RPA-3.0 0000000000000000 00000000\n')
COPY_FIELD = 'slay_cabin_copy_ranges'
IVF = Struct('<4sHH4sHHIIII')
PICTURE = Struct('<IQ')


def route(profile,item):
    if (profile.get('profile_id'),profile.get('version'))==FONT_PROFILE:
        from .slay_font_donors import PATHS
        return item['name']==item['path'] and item['name'] in {RPA,*PATHS}
    return (profile.get('profile_id'),profile.get('version'))in (PROFILE,OPAQUE_PROFILE,UI_PROFILE,POLISH_UI_PROFILE,POLISH_GALLERY_PROFILE,SLAY_VIRTUAL_GALLERY_PROFILE) and item['name']==item['path']==RPA


def cabin_selection(plan, uploads, profile_lookup):
    tagged = [row for row in uploads if row['path'].partition('/')[0].casefold()==PREFIX]
    loose = any(row['path'].casefold()==('game/'+MEMBER).casefold() for row in uploads)
    if not tagged and not loose:
        return None
    profile=profile_lookup()
    selected=(profile.get('profile_id'),profile.get('version'))==PROFILE
    require(not (loose and selected),'The selected Cabin movie is edited inside its original RPA','conflict')
    if not tagged:
        return None
    require(selected,'Choose the optional Slay English Enter Cabin final-picture preset','lineage')
    require(len(tagged)==1 and tagged[0]['path']==UPLOAD and IVF.size+PICTURE.size+10<tagged[0]['size']<=MAX_DONOR,
            'Provide one bounded, exact Enter Cabin final-picture IVF')
    stock=[row for row in plan['files'] if row['name']==row['path']==RPA]
    require(len(stock)==1 and (stock[0].get('size'),stock[0].get('sha256'))==(STOCK_SIZE,STOCK_SHA),
            'Capture the original Slay English archive before preparing its last movie frame','lineage')
    return tagged[0]


def selections(plan, uploads, profile_lookup):
    from . import slay_font_donors as fonts
    watched = {path.casefold() for path in fonts.PATHS}
    if any(row['path'].partition('/')[0].casefold()==fonts.PREFIX or row['path'].casefold() in watched for row in uploads):
        profile = profile_lookup()
        font_selection = fonts.selections(plan,uploads,(profile.get('profile_id'),profile.get('version'))==FONT_PROFILE)
        if font_selection:
            return font_selection
    from . import slay_opaque_final_pictures as opaque
    return opaque.selections(plan, uploads, profile_lookup) or cabin_selection(plan, uploads, profile_lookup)

def picture(donor, *, rate=None):
    rate = RATE if rate is None else rate
    require(IVF.size+PICTURE.size+10<len(donor)<=MAX_DONOR,'Prepared Cabin donor exceeds its picture bounds')
    header=IVF.unpack_from(donor)
    require(header==(b'DKIF',0,IVF.size,b'VP80',*GEOMETRY,*rate,1,0),
            'Cabin donor requires one VP8 picture at the original 1920×1080 rate')
    size,pts=PICTURE.unpack_from(donor,IVF.size)
    body=donor[IVF.size+PICTURE.size:]
    flags=int.from_bytes(body[:3],'little')
    require(pts==0 and size==len(body) and not flags&1 and flags&16 and flags>>5<len(body)-10
            and body[3:6]==b'\x9d\x01\x2a' and unpack_from('<HH',body,6)==GEOMETRY,
            'The Cabin replacement must be a self-contained visible VP8 keyframe')
    return body


def tables(probe,path,report,check):
    fields=('stream=index,codec_type,codec_name,profile,width,height,pix_fmt,r_frame_rate,time_base,sample_rate,channels:'
            'stream_tags=alpha_mode:packet=stream_index,pts,dts,duration,flags,pos,size,data_hash:format=duration')
    args=('-v','error','-protocol_whitelist','file','-f','webm','-show_data_hash','sha256',
          '-show_entries',fields,'-of','json',path)
    return json.loads(trace(probe,args,report,check,maximum=1024**2))


def frames(decoder,path,report,check,*,frame_count=None):
    frame_count = FRAME_COUNT if frame_count is None else frame_count
    maximum = max(128*1024, frame_count*150 + 4096)
    threads = '2' if frame_count == FRAME_COUNT else '4'
    args=('-nostdin','-v','error','-xerror','-err_detect','explode','-protocol_whitelist','file','-f','webm',
          '-threads',threads,'-copyts','-i',path,'-map','0:v:0','-an','-fps_mode','passthrough',
          '-enc_time_base:v','demux','-pix_fmt','yuv420p','-threads:v','1','-f','framehash','-hash','sha256','-')
    log=trace(decoder,args,report,check,maximum=maximum)
    rows=[tuple(cell.strip() for cell in line.split(b',')) for line in log.splitlines() if not line.startswith(b'#')]
    require(b'#dimensions 0: 1920x1080' in log and b'#tb 0: 1/1000' in log and len(rows)==frame_count
            and all(len(row)==6 and row[4]==b'3110400' and len(row[5])==64 for row in rows),
            'Cabin native decoder returned mismatching picture geometry or timing')
    return rows


def exact_streams(state):
    video,audio=state['streams']
    require((video['codec_name'],video['pix_fmt'],video['width'],video['height'],video['r_frame_rate'],
             video['time_base'])==('vp8','yuv420p',*GEOMETRY,'30000/1001','1/1000')
            and not video.get('tags') and (audio['codec_name'],audio['sample_rate'],audio['channels'])==('opus','48000',2),
            'Expected the opaque exact VP8 and Opus stock Cabin movie')
    values=[row for row in state['packets'] if row['stream_index']==video['index']]
    require(len(values)==FRAME_COUNT and len(state['packets'])-len(values)==OPUS_COUNT,
            'Cabin stream packet counts differ from stock')
    return values[-1]


def cues(data,item,places,types):
    out=bytearray(data[item.start:item.end])
    for point in splice.qualified_children(data,item,(0xbb,)):
        time,location=splice.qualified_children(data,point,(0xb3,0xb7))
        track,cluster=splice.qualified_children(data,location,(0xf7,0xf1))
        old=ebml.unsigned(data,cluster)
        require((time.code,location.code,track.code,cluster.code)==(0xb3,0xb7,0xf7,0xf1)
                and ebml.unsigned(data,track)==1 and types.get(old)==splice.CLUSTER,
                'Cabin Cue no longer refers to a known video cluster')
        ebml.overwrite_unsigned(out,item.start,cluster,places[old].segment_position)
    return bytes(out)


def replace(stock,selected,donor,*,frame_count=None):
    frame_count = FRAME_COUNT if frame_count is None else frame_count
    header,segment=ebml.elements(stock,0,len(stock))
    require((header.code,segment.code)==(0x1a45dfa3,splice.SEGMENT),'Unexpected Cabin WebM shape')
    nodes=splice.qualified_children(stock,segment,(splice.SEEK_HEAD,0xec,0x1549a966,0x1654ae6b,
                                                   0x1254c367,splice.CLUSTER,splice.CUES))
    video=[]
    for cluster in (item for item in nodes if item.code==splice.CLUSTER):
        for block in splice.qualified_children(stock,cluster,(0xe7,0xa3,0xa0)):
            if block.code==0xa3:
                track,flags=ebml.vint(stock,block.body,block.end)
                if track==1:
                    video.append((cluster,block,flags))
            elif block.code==0xa0:
                block_record,=splice.qualified_children(stock,block,(0xa1,0x75a2))[:1]
                track,_=ebml.vint(stock,block_record.body,block_record.end)
                require(block_record.code==0xa1 and track!=1,'Cabin picture contains a native BlockGroup')
    require(len(video)==frame_count,'Cabin picture blocks changed')
    cluster,block,flags=video[-1]
    require(block.body==int(selected['pos']) and stock[flags+2] in (0,128)
            and block.end-flags-3==int(selected['size'])
            and sha256(stock[flags+3:block.end]).hexdigest()==selected['data_hash'].split(':',1)[1],
            'The prepared Cabin donor may replace only its exact terminal video picture')
    marked=stock[:flags+2]+b'\x80'+stock[flags+3:]
    new_cluster,relocated,changed=splice.rebuilt_cluster(marked,cluster,{block.body:(selected,donor)})
    require(changed=={block.body},'The exact final Cabin video block was not rewritten')
    places,types={},{}
    cursor=0
    for node in nodes:
        old=node.start-segment.body
        places[old]=splice.Placement(cursor,relocated if node==cluster else None)
        types[old]=node.code
        cursor+=len(new_cluster) if node==cluster else node.end-node.start
    out=BytesIO()
    out.write(stock[:segment.size_start])
    out.write(ebml.size_bytes(cursor,segment.body-segment.size_start))
    spans=[]
    for node in nodes:
        destination=out.tell()
        if node==cluster:
            item=new_cluster
        elif node.code==splice.SEEK_HEAD:
            item=splice.rebuilt_seek_head(stock,node,places,types)
        elif node.code==splice.CUES:
            first=next(iter(splice.qualified_children(stock,node,(0xbb,))))
            position=splice.qualified_children(stock,first,(0xb3,0xb7))[1]
            fields=tuple(child.code for child in ebml.elements(stock,position.body,position.end))
            if fields==(0xf7,0xf1,0xf0):
                item=splice.rebuilt_cues(stock,node,places,types)
            else:
                item=cues(stock,node,places,types)
        else:
            item=stock[node.start:node.end]
        out.write(item)
        if item==stock[node.start:node.end]:
            spans.append((node.start,destination,len(item)))
    require(out.tell()==segment.body+cursor,'Cabin replacement changed its ledger extent')
    return out.getvalue(),spans


def verify(a,b,before_frames,after_frames,tail):
    require(a['streams']==b['streams'] and a['format']==b['format'],'Cabin stream metadata changed')
    old,new=a['packets'],b['packets']
    require(len(old)==len(new),'Cabin packet count changed')
    for first,last in zip(old,new,strict=True):
        require(all(first.get(key)==last.get(key) for key in ('stream_index','pts','dts','duration')),
                'Cabin source packet clocks changed')
        if first is tail:
            require(first['data_hash']!=last['data_hash'] and 'K' in last['flags'],'No new Cabin final picture')
        else:
            require(first['data_hash']==last['data_hash'] and first['flags']==last['flags'],
                    'Cabin earlier picture or audio payload changed')
    require(before_frames[:-1]==after_frames[:-1] and before_frames[-1][:-1]==after_frames[-1][:-1]
            and before_frames[-1][-1]!=after_frames[-1][-1],
            'Cabin native decode altered earlier pictures or final picture timing')


@contextmanager
def prepare_cabin(runtime,profile,plan,outputs,originals,extras,scratch,check):
    selected=selections(plan,extras,lambda:profile)
    if selected is None:
        yield outputs,extras
        return
    base,=(row for row in outputs if row['name']==RPA)
    original=Path(originals[RPA])
    merged=Path(base['path'])
    codec=runtime.game_assets.get_archive_codec(*ARCHIVE_CODEC)
    with TemporaryDirectory(dir=scratch,prefix='sn-slay-cabin-final-') as folder,ExitStack() as stack:
        room=Path(folder)
        decoder,probe=stack.enter_context(trusted_tools(check))
        read=lambda path:stack.enter_context(open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True))
        stock,working=read(original),read(merged)
        require(hash_stream(stock,STOCK_SIZE,check)=={'size':STOCK_SIZE,'sha256':STOCK_SHA}
                and hash_stream(working,STOCK_SIZE+MARGIN,check)=={key:base[key] for key in ('size','sha256')},
                'Captured Slay input or approved native export differs','source_changed')
        stock.seek(0)
        working.seek(0)
        pristine,current=(codec.inspect(handle,ARCHIVE_CONFIG) for handle in (stock,working))
        old,incoming=(next(item for item in book.members if item.name==MEMBER) for book in (pristine,current))
        require(old==incoming and old.size==MOVIE_SIZE,'Another native step changed the Cabin movie','conflict')
        path=room/'stock.webm'
        with path.open('xb') as copied:
            codec.read_member(working,current,incoming.key,copied,ARCHIVE_CONFIG)
        raw=path.read_bytes()
        require(len(raw)==MOVIE_SIZE and sha256(raw).hexdigest()==MOVIE_SHA,'Wrong Cabin native movie fingerprint')
        donor=room/'donor.ivf'
        checked_copy(selected['source'],donor,{key:selected[key] for key in ('size','sha256')},MAX_DONOR,check)
        before=tables(probe,path,room/'stock-packets.json',check)
        tail=exact_streams(before)
        try:
            change,spans=replace(raw,tail,picture(donor.read_bytes()))
        except (KeyError,ValueError,OverflowError,TypeError):
            require(False,'Cabin prepared donor could not preserve its exact native WebM layout')
        revised=room/'localized.webm'
        revised.write_bytes(change)
        after=tables(probe,revised,room/'output-packets.json',check)
        verify(before,after,frames(decoder,path,room/'before-frames.txt',check),
               frames(decoder,revised,room/'after-frames.txt',check),tail)
        output=room/'localized.rpa'
        with output.open('xb') as target:
            codec.rebuild(working,current,{incoming.key:BytesIO(change)},target,ARCHIVE_CONFIG)
        with output.open('rb') as target:
            qualified=codec.inspect(target,ARCHIVE_CONFIG)
            final,=(item for item in qualified.members if item.name==MEMBER)
            require(final.state.offset>=STOCK_SIZE and final.size==len(change)
                    and all(a==b if a.name!=MEMBER else a.key==b.key and a.name==b.name
                            for a,b in zip(current.members,qualified.members,strict=True)),
                    'The final Cabin rebuild changed unrelated archive members')
            reopened=BytesIO()
            codec.read_member(target,qualified,final.key,reopened,ARCHIVE_CONFIG)
            require(reopened.getvalue()==change,'Cabin native archive did not reopen the exact validated movie')
            target.seek(0)
            evidence=hash_stream(target,STOCK_SIZE+MARGIN,check)
        ranges=((HEADER_BYTES,HEADER_BYTES,STOCK_SIZE-HEADER_BYTES),*(
            (old.state.offset+source,final.state.offset+destination,length) for source,destination,length in spans))
        row=dict(base,**evidence,path=output,**{COPY_FIELD:ranges})
        yield [row if item is base else item for item in outputs],[item for item in extras if item is not selected]


@contextmanager
def prepare_ui_stock(plan,outputs,extras):
    indexed = [row for row in plan['files'] if row['name']==row['path']==RPA]
    outputs_for_source = [row for row in outputs if row['name']==RPA]
    require(len(indexed)==1 and len(outputs_for_source)==1,'The exact Slay UI patch archive is required')
    stock, = indexed
    output, = outputs_for_source
    require((stock.get('size'),stock.get('sha256'))==(STOCK_SIZE,STOCK_SHA),
            'The Slay UI source fingerprint changed', 'source_changed')
    require(STOCK_SIZE<=output['size']<=STOCK_SIZE+MARGIN,'The Slay UI export exceeds its bounded RPA append layout')
    ranges = ((HEADER_BYTES,HEADER_BYTES,STOCK_SIZE-HEADER_BYTES),)
    # The shared shifted encoder checks the whole claimed retained interval
    # byte-for-byte before it finishes the stock-relative payload.
    yield [dict(row,**{COPY_FIELD:ranges}) if row is output else row for row in outputs],extras


@contextmanager
def prepare(runtime,profile,plan,outputs,originals,extras,scratch,check):
    if (profile.get('profile_id'),profile.get('version'))==FONT_PROFILE:
        from .slay_font_donors import prepare as font_outputs
        with prepare_ui_stock(plan,outputs,extras) as (rows,remaining):
            with font_outputs(plan,rows,remaining,scratch,check,COPY_FIELD) as prepared:
                yield prepared
        return
    if (profile.get('profile_id'),profile.get('version'))in (UI_PROFILE,POLISH_UI_PROFILE,POLISH_GALLERY_PROFILE,SLAY_VIRTUAL_GALLERY_PROFILE):
        with prepare_ui_stock(plan,outputs,extras) as prepared:
            yield prepared
        return
    handler=prepare_cabin
    if (profile.get('profile_id'),profile.get('version'))==OPAQUE_PROFILE:
        from .slay_opaque_final_pictures import prepare as handler
    with handler(runtime,profile,plan,outputs,originals,extras,scratch,check) as prepared:
        yield prepared
