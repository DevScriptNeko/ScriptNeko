# SPDX-License-Identifier: GPL-3.0-only
"""Apply disjoint, prepared final VP8 pictures to an exact opaque Slay RPA."""

from contextlib import contextmanager, ExitStack
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import GameAssetError
from . import slay_cabin_final_picture as legacy
from .game_patch_cinderella_compact import checked_copy
from .game_patch_tokyo_babel_mpeg import trace,trusted_tools
from .trails_vp9_media import require


PREFIX='scriptneko-slay-opaque'
ALIASES=('images/_animations/cutscenes/cabin_cutscene_empty.webm',
         'images/_animations/cutscenes/cabin_cutscene_knife.webm')
CATALOGUE=Path(__file__).with_name('slay_opaque_final_pictures.json')


def catalogue():
    result=json.loads(CATALOGUE.read_bytes())['slots']
    require(set(result)=={'enter-cabin','ending-reality','pristine-reality','menu'},
            'Slay opaque picture catalogue is incomplete')
    return result


def selections(plan,uploads,lookup):
    declarations=[item for item in uploads if item['path'].partition('/')[0].casefold()==PREFIX]
    candidates=catalogue()
    aliases={('game/'+path).casefold() for path in ALIASES}
    forbidden=aliases|{('game/'+record['name']).casefold() for record in candidates.values()}
    reserved=any(item['path'].casefold() in forbidden for item in uploads)
    identity=lookup() if declarations or reserved else {}
    active=(identity.get('profile_id'),identity.get('version'))==legacy.OPAQUE_PROFILE
    require(not (active and reserved),'Embedded or unresolved Slay movie paths cannot be supplied as loose files','conflict')
    if not declarations:
        return {}
    require(active,'Choose the optional English opaque final-pictures preset','lineage')
    result={}
    for row in declarations:
        prefix,_,file=row['path'].partition('/')
        kind=file.removesuffix('.ivf')
        require(prefix==PREFIX and file==kind+'.ivf' and kind in candidates and kind not in result,
                'Choose one distinct qualified opaque slot per prepared IVF','conflict')
        require(legacy.IVF.size+legacy.PICTURE.size+10<row['size']<=legacy.MAX_DONOR,
                'A prepared opaque picture exceeds its admitted IVF byte bounds','limit')
        result[kind]=row
    stock=[row for row in plan['files'] if row['name']==row['path']==legacy.RPA]
    require(len(stock)==1 and (stock[0].get('size'),stock[0].get('sha256'))==(legacy.STOCK_SIZE,legacy.STOCK_SHA),
            'Capture the exact stock English Slay archive before preparing any opaque movie','lineage')
    return result


def opaque(raw):
    ebml,splice=legacy.ebml,legacy.splice
    header,segment=ebml.elements(raw,0,len(raw))
    require((header.code,segment.code)==(0x1a45dfa3,splice.SEGMENT),'Unexpected Slay media header')
    tracks,=(item for item in ebml.elements(raw,segment.body,segment.end) if item.code==0x1654ae6b)
    video=[]
    for entry in ebml.elements(raw,tracks.body,tracks.end):
        if entry.code!=0xae:
            continue
        fields=tuple(ebml.elements(raw,entry.body,entry.end))
        kind,=(item for item in fields if item.code==0x83)
        if ebml.unsigned(raw,kind)==1:
            video.extend(item for item in fields if item.code==0xe0)
    picture,=video
    alpha=[ebml.unsigned(raw,item) for item in ebml.elements(raw,picture.body,picture.end) if item.code==0x53c0]
    require(alpha in ([],[0]),'Slay AlphaMode=1 is outside the opaque final-picture preset')
    for node in ebml.elements(raw,segment.body,segment.end):
        if node.code!=splice.CLUSTER:
            continue
        for group in ebml.elements(raw,node.body,node.end):
            if group.code!=0xa0:
                continue
            children=tuple(ebml.elements(raw,group.body,group.end))
            block,=(item for item in children if item.code==0xa1)
            track,_=ebml.vint(raw,block.body,block.end)
            require(track!=1,'Opaque Slay video must use its qualified simple blocks')


def tables(probe,path,report,check):
    fields=('stream=index,codec_type,codec_name,profile,width,height,pix_fmt,r_frame_rate,time_base,sample_rate,'
            'channels,extradata_hash:stream_tags=alpha_mode:packet=stream_index,pts,dts,duration,flags,'
            'pos,size,data_hash:format=duration,start_time')
    args=('-v','error','-protocol_whitelist','file','-f','webm','-show_data_hash','sha256',
          '-show_entries',fields,'-of','json',path)
    return json.loads(trace(probe,args,report,check,maximum=12*1024**2))


def final_packet(data,slot):
    video,*audio=data['streams']
    rates='/'.join(map(str,slot['rate']))
    require((video['codec_type'],video['codec_name'],video['pix_fmt'],video['width'],video['height'],
             video['r_frame_rate'],video['time_base'])==('video','vp8','yuv420p',1920,1080,rates,'1/1000')
            and not video.get('tags'),'Expected the exact opaque Slay VP8 stream')
    require([row['codec_name'] for row in audio]==([slot['audio_codec']] if slot['audio_codec'] else []),
            'Slay audio codec differs from the qualified native slot')
    if audio:
        require(audio[0]['codec_type']=='audio' and audio[0]['sample_rate']=='48000' and audio[0]['channels']==2
                and audio[0].get('extradata_hash','').startswith('SHA256:'), 'Slay source audio metadata differs')
    rows=[row for row in data['packets'] if row['stream_index']==video['index']]
    require(len(rows)==slot['video_frames'] and len(data['packets'])-len(rows)==slot['audio_packets']
            and 'K' in rows[0]['flags'],'Slay source picture or audio packet count differs')
    return rows[-1]


def merge_spans(original,edited,spans):
    ebml,splice=legacy.ebml,legacy.splice
    _,before=ebml.elements(original,0,len(original))
    _,after=ebml.elements(edited,0,len(edited))
    old=[node for node in ebml.elements(original,before.body,before.end) if node.code==splice.CLUSTER]
    new=[node for node in ebml.elements(edited,after.body,after.end) if node.code==splice.CLUSTER]
    amended=[(a,b) for a,b in zip(old,new,strict=True)
             if original[a.start:a.end]!=edited[b.start:b.end]]
    (left,right),=amended
    for a,b in zip(ebml.elements(original,left.body,left.end),ebml.elements(edited,right.body,right.end),strict=True):
        require(a.code==b.code,'Slay rewritten cluster reordered native blocks')
        if original[a.start:a.end]==edited[b.start:b.end]:
            spans.append((a.start,b.start,a.end-a.start))
    merged=[]
    for source,destination,count in sorted(spans,key=lambda row:row[1]):
        if merged and (merged[-1][0]+merged[-1][2],merged[-1][1]+merged[-1][2])==(source,destination):
            previous=merged[-1]
            merged[-1]=(previous[0],previous[1],previous[2]+count)
        else:
            merged.append((source,destination,count))
    return merged


def qualify(raw,slot,upload,room,tools,check):
    original=room/'stock.webm'
    donor=room/'prepared.ivf'
    revised=room/'localized.webm'
    original.write_bytes(raw)
    checked_copy(upload['source'],donor,{key:upload[key] for key in ('size','sha256')},legacy.MAX_DONOR,check)
    decoder,probe=tools
    before=tables(probe,original,room/'stock-packets.json',check)
    tail=final_packet(before,slot)
    try:
        extracted=legacy.picture(donor.read_bytes(),rate=tuple(slot['rate']))
        edited,spans=legacy.replace(raw,tail,extracted,frame_count=slot['video_frames'])
        copies=merge_spans(raw,edited,spans)
    except (KeyError,ValueError,OverflowError,TypeError) as error:
        raise GameAssetError('invalid','Opaque Slay donor could not preserve its stock packet layout') from error
    require(sum(row[2] for row in copies)>len(raw)*0.95,'Slay prepared picture changed too much of the stock movie')
    revised.write_bytes(edited)
    after=tables(probe,revised,room/'localized-packets.json',check)
    previous=legacy.frames(decoder,original,room/'stock-decoded.txt',check,frame_count=slot['video_frames'])
    following=legacy.frames(decoder,revised,room/'localized-decoded.txt',check,frame_count=slot['video_frames'])
    legacy.verify(before,after,previous,following,tail)
    original.unlink()
    donor.unlink()
    return revised,{'size':len(edited),'sha256':sha256(edited).hexdigest()},copies


def captured(codec,stock,working,chosen,slots):
    pristine,current=(codec.inspect(stream,legacy.ARCHIVE_CONFIG) for stream in (stock,working))
    old_by_name={member.name:member for member in pristine.members}
    current_by_name={member.name:member for member in current.members}
    intervals=[]
    selected={}
    for tag in chosen:
        record=slots[tag]
        name=record['name']
        old,incoming=old_by_name[name],current_by_name[name]
        require(old==incoming and old.size==record['size'],'Another native step changed a selected Slay movie','conflict')
        data=BytesIO()
        codec.read_member(working,current,incoming.key,data,legacy.ARCHIVE_CONFIG)
        raw=data.getvalue()
        require(len(raw)==record['size'] and sha256(raw).hexdigest()==record['sha256'],
                'Selected Slay stock movie fingerprint differs','source_changed')
        try:
            opaque(raw)
        except (ValueError,TypeError,OverflowError) as error:
            raise GameAssetError('invalid','Unqualified opaque Slay video envelope') from error
        intervals.append((old.state.offset,old.state.offset+old.size))
        selected[tag]=(old,raw)
    intervals.sort()
    require(all(older[1]<=newer[0] for older,newer in zip(intervals,intervals[1:])),
            'Selected Slay native movie extents overlap','conflict')
    return current,selected


def finalized(codec,output,original_index,selected,validated,checkpoint):
    with output.open('rb') as stream:
        index=codec.inspect(stream,legacy.ARCHIVE_CONFIG)
        allowed={old.name:tag for tag,(old,_) in selected.items()}
        spans=[(legacy.HEADER_BYTES,legacy.HEADER_BYTES,legacy.STOCK_SIZE-legacy.HEADER_BYTES)]
        movies={}
        for original,updated in zip(original_index.members,index.members,strict=True):
            if original.name not in allowed:
                require(original==updated,'Opaque Slay rebuild altered an unrelated archive member')
                continue
            tag=allowed[original.name]
            _,expected,copies=validated[tag]
            require((original.name,original.key)==(updated.name,updated.key)
                    and updated.state.offset>=legacy.STOCK_SIZE and updated.size==expected['size'],
                    'Opaque Slay rebuilt movie changed its native member identity or extent')
            view=BytesIO()
            codec.read_member(stream,index,updated.key,view,legacy.ARCHIVE_CONFIG)
            require(sha256(view.getbuffer()).hexdigest()==expected['sha256'],
                    'Opaque Slay rebuilt movie did not reopen with its validated bytes')
            for start,destination,count in copies:
                spans.append((original.state.offset+start,updated.state.offset+destination,count))
            movies[tag]=updated
        require(set(movies)==set(selected),'Opaque Slay rebuild omitted a selected movie')
        maximum=legacy.STOCK_SIZE+legacy.MARGIN+sum(row[1]['size'] for row in validated.values())
        stream.seek(0)
        size=hash_stream(stream,maximum,checkpoint)
    return size,tuple(sorted(spans,key=lambda row:row[1]))


@contextmanager
def prepare(runtime,profile,plan,outputs,originals,extras,scratch,checkpoint):
    chosen=selections(plan,extras,lambda:profile)
    if not chosen:
        yield outputs,extras
        return
    source,=(row for row in outputs if row['name']==legacy.RPA)
    slots=catalogue()
    codec=runtime.game_assets.get_archive_codec(*legacy.ARCHIVE_CODEC)
    original,merged=Path(originals[legacy.RPA]),Path(source['path'])
    with ExitStack() as stack:
        def opened(path):
            return stack.enter_context(open_readonly(path.parent,path.name,prevent_changes=True,writable_parents=True))
        stock,working=opened(original),opened(merged)
        require(hash_stream(stock,legacy.STOCK_SIZE,checkpoint)=={'size':legacy.STOCK_SIZE,'sha256':legacy.STOCK_SHA}
                and hash_stream(working,legacy.STOCK_SIZE+legacy.MARGIN,checkpoint)=={key:source[key] for key in ('size','sha256')},
                'Captured Slay input or approved native export differs','source_changed')
        stock.seek(0)
        working.seek(0)
        index,selected=captured(codec,stock,working,chosen,slots)
        folder=Path(stack.enter_context(TemporaryDirectory(dir=scratch,prefix='sn-slay-opaque-final-')))
        tools=stack.enter_context(trusted_tools(checkpoint))
        validated={}
        for tag,upload in chosen.items():
            room=folder/tag
            room.mkdir()
            validated[tag]=qualify(selected[tag][1],slots[tag],upload,room,tools,checkpoint)
        output=folder/'opaque-final-pictures.rpa'
        inputs={selected[tag][0].key:stack.enter_context(edited.open('rb'))
                for tag,(edited,_,_) in validated.items()}
        with output.open('xb') as target:
            codec.rebuild(working,index,inputs,target,legacy.ARCHIVE_CONFIG)
        evidence,spans=finalized(codec,output,index,selected,validated,checkpoint)
        changed=dict(source,**evidence,path=output,**{legacy.COPY_FIELD:spans})
        consumed={item['path'] for item in chosen.values()}
        yield [changed if row is source else row for row in outputs],[item for item in extras if item['path'] not in consumed]
