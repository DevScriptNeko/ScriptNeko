# SPDX-License-Identifier: GPL-3.0-only
"""Verify four exact dual-audio Matroska boot variants and derive stock copy ranges."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from struct import unpack

from scriptneko.adapters.game_patch_webm import (
    CUES, CLUSTER, EBML, INFO, SEEK, SEGMENT, TAGS, TRACKS, VOID,
    check_cues,elements,fields,raw,require,seek_index,unsigned,
)


CODEC_ID = ('profile_highway_blossoms_graphics:steam-windows-exact-en-boot-stock-v12','1.13.0')
PREFIX = 'scriptneko-highway-boot/'
MEDIA_PREFIX = 'game/media/NamiTools-ElanBootLogo-HBlossoms-Akemi-'
MAX_MEDIA = 64*1024**2
CLOCK, SIMPLE, GROUP, BLOCK, DURATION = 0xE7,0xA3,0xA0,0xA1,0x9B


@dataclass(frozen=True)
class Fixture:
    stock_bytes: int
    digest: str
    count: int
    start: int
    stop: int
    width: int
    height: int
    audio_blocks_each: int


CATALOG = {
    '1080p60.mkv':Fixture(6678018,'618607d90ccf1ac61d9f73d69a7e968e157ad9f207d422f8676b45cf89f517b9',565,256,384,1920,1080,16),
    '1080p120.mkv':Fixture(9947588,'b32486f3f5ab62f57d4f4d47bc6ffb2ac07683bd9ec295003e007166d0726a56',1130,640,768,1920,1080,21),
    '2160p60.mkv':Fixture(17116228,'7c1f977310e868c245822582b3b6ad009b5470a5819ed38cf343d147657965ac',565,256,384,3840,2160,21),
    '2160p120.mkv':Fixture(27053492,'4322e8efa434a5da7b9d2476b85da42038626484d8bf04da06d14de8e63f5375',1130,640,768,3840,2160,27),
}


@dataclass(frozen=True)
class Body:
    top: tuple
    clusters: tuple
    keyframes: dict


def extent(item):
    return item.end-item.start


def media_layout(data,checkpoint):
    stream=BytesIO(data)
    top=list(elements(stream,0,len(data),2))
    require(len(top)==2 and tuple(row.key for row in top)==(EBML,SEGMENT),'Unexpected boot document envelope')
    header,segment=top
    identification=fields(stream,header,{0x4282},{0x4286,0x42F7,0x42F2,0x42F3,0x4287,0x4285})
    require(raw(stream,identification[0x4282])==b'matroska','Matroska boot document required')
    sequence=tuple(elements(stream,segment.data_start,segment.end,80))
    primary={row.key:row for row in sequence if row.key not in (CLUSTER,VOID)}
    require(tuple(primary)==(SEEK,INFO,TRACKS,CUES,TAGS),'Unexpected boot Matroska header set')
    require(sum(item.key not in {CLUSTER,VOID} for item in sequence)==len(primary),'Repeated boot Matroska headers')
    seek_index(stream,primary[SEEK],primary,segment.data_start)
    result,keys=[],{}
    last_time=-1
    for cluster in (item for item in sequence if item.key==CLUSTER):
        checkpoint()
        blocks=tuple(elements(stream,cluster.data_start,cluster.end,2500))
        require(bool(blocks) and blocks[0].key==CLOCK,'Missing cluster clock')
        clock=unsigned(stream,blocks[0])
        require(clock>last_time,'Unordered boot movie cluster clocks')
        last_time=clock
        events=[]
        for ordinal,item in enumerate(blocks[1:],1):
            require(item.key in (SIMPLE,GROUP),'Unexpected Matroska boot block')
            if item.key==GROUP:
                group=fields(stream,item,{BLOCK,DURATION})
                inner=group[BLOCK]
            else:
                inner=item
            start=inner.data_start
            require(inner.end>start+4,'Invalid boot Matroska packet extent')
            track,time,flags=unpack('>BhB',data[start:start+4])
            require(track in (0x81,0x82,0x83)
                    and (track!=0x81 or (item.key==SIMPLE and not flags&6)),
                    'Invalid boot Matroska packet or track')
            frame=track==0x81
            if frame and flags&0x80:
                mark=clock+time
                require(mark not in keys,'Boot video contains duplicate keyframe clocks')
                keys[mark]=(cluster.start-segment.data_start,item.start-cluster.data_start,ordinal)
            events.append((item,inner,track,flags,clock+time))
        result.append((blocks[0],tuple(events)))
    check_cues(stream,primary[CUES],keys)
    return Body((header,*sequence),tuple(result),keys)


def verify(original,candidate,fact,checkpoint):
    require(0<len(candidate)<=MAX_MEDIA and original!=candidate,'Prepared boot file must be bounded and changed')
    require((len(original),sha256(original).hexdigest())==(fact.stock_bytes,fact.digest),
            'Boot stock fingerprint differs')
    stock,target=media_layout(original,checkpoint),media_layout(candidate,checkpoint)
    require(tuple(stock.keyframes)==tuple(target.keyframes)
            and tuple(row.key for row in stock.top)==tuple(row.key for row in target.top)
            and len(stock.clusters)==len(target.clusters),'Prepared boot indexes, clips or clocks differ')
    pending=[]

    def preserved(left,right,start_left=None,start_right=None,span=None):
        p=left.start if start_left is None else start_left
        q=right.start if start_right is None else start_right
        size=extent(left) if span is None else span
        require(size>0 and q+size<=right.end and p+size<=left.end
                and original[p:p+size]==candidate[q:q+size],'Prepared boot changed bytes outside its video route')
        pending.append((p,q,size))

    for left,right in zip(stock.top,target.top,strict=True):
        if left.key not in {CLUSTER,SEEK,CUES}:
            require(extent(left)==extent(right),'Immutable boot Matroska element size differs')
            preserved(left,right)
    next_video=0
    audio=[0,0]
    changed=[]
    for (clock,previous),(edited_clock,current) in zip(stock.clusters,target.clusters,strict=True):
        require(extent(clock)==extent(edited_clock) and len(previous)==len(current),
                'Prepared boot changed its clusters')
        preserved(clock,edited_clock)
        for before,after in zip(previous,current,strict=True):
            left,inner,track,flags,pts=before
            right,revised,rtrack,rflags,rpts=after
            require((left.key,track,flags,pts)==(right.key,rtrack,rflags,rpts),'Prepared boot changed tracks or timestamps')
            if track!=0x81:
                require(extent(left)==extent(right),'Compiled FLAC block size differs')
                preserved(left,right)
                audio[track-0x82]+=1
                continue
            video=next_video
            next_video+=1
            if extent(left)==extent(right) and original[left.start:left.end]==candidate[right.start:right.end]:
                preserved(left,right)
                continue
            require(fact.start<=video<fact.stop and left.key==SIMPLE,'Boot segment changed outside approved simple-block GOP')
            preserved(inner,revised,inner.data_start,revised.data_start,4)
            changed.append(video)
    require(next_video==fact.count and audio==[fact.audio_blocks_each]*2 and bool(changed),
            'Prepared boot stream inventory differs from stock')
    # Coalesce only exactly adjacent source and destination extents.
    compact=[]
    for start,destination,size in sorted(pending,key=lambda item:item[1]):
        if compact:
            p,q,length=compact[-1]
            require(q+length<=destination,'Overlapping boot stock copy intervals')
            if (p+length,q+length)==(start,destination):
                compact[-1]=p,q,length+size
                continue
        compact.append((start,destination,size))
    return tuple(compact),tuple(changed),tuple(audio)
