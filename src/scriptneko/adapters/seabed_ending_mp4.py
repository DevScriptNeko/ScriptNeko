# SPDX-License-Identifier: GPL-3.0-only
"""Lossless carrier projection for one admitted SeaBed ending GOP."""

from bisect import bisect_right
from dataclasses import dataclass
from struct import pack, unpack_from

from . import dacapo3r_variable_mp4 as native


PROFILE = ('profile_seabed_sample:windows-583090-en-optional-ending-gop', '1.2.0')
DEFAULT = ('profile_seabed_sample:windows-583090-en-combined-v1', '1.1.0')
ENDING = 'SeaBed_Data/StreamingAssets/ed.mp4'
UPLOAD = 'scriptneko-seabed/ending-5370-5400.mp4'
SIZE = 265681933
PIN = '9d095bb2d74f8d1108336918bc672f78dc5029495e55d5a48f72511ff03ea3d2'
FIRST, STOP = 5370, 5400
PICTURES, AUDIO = 6429, 10055
DONOR_MAX = 8*1024**2
TABLE_MAX = 2*1024**2
require = native.require
VIDEO_TABLES = (b'stsd',b'stts',b'stss',b'stsc',b'stsz',b'stco')
AUDIO_TABLES = (b'stsd',b'stts',b'stsc',b'stsz',b'stco',b'sgpd',b'sbgp')


def at(handle, offset, count):
    require(0<=offset and 0<=count<=DONOR_MAX,'SeaBed film read exceeds the admitted extent','limit')
    handle.seek(offset)
    data=handle.read(count)
    require(len(data)==count,'SeaBed MP4 is truncated')
    return data


def layout(handle, *, donor=False):
    size=handle.seek(0,2)
    require(0<size<=DONOR_MAX if donor else 0<size<=SIZE+DONOR_MAX,'SeaBed film exceeds its exact capacity','limit')
    start=0
    atoms=[]
    for kind in (b'ftyp',b'free',b'mdat',b'moov'):
        length,actual=unpack_from('>I4s',at(handle,start,8))
        require(actual==kind and 8<=length<=size-start,'SeaBed top-level MP4 structure differs')
        atoms.append(native.Atom(kind,start,start+length))
        start+=length
    require(start==size,'Unexpected bytes after the SeaBed film')
    front=atoms[2].start
    require(front<=1024 and atoms[3].end-atoms[3].start<=TABLE_MAX,'SeaBed front fields or sample index exceed bounds')
    return atoms[2],atoms[3]


@dataclass(frozen=True)
class Lanes:
    media: object
    index: object
    raw: bytes
    root: object
    tracks: tuple
    sizes: tuple
    chunks: tuple
    spans: tuple
    sync: tuple


def inspect(handle, *, donor=False):
    mdat,moov=layout(handle,donor=donor)
    raw=at(handle,moov.start,moov.end-moov.start)
    root,=native.atoms(raw,0,len(raw))
    views=[]
    for track in (item for item in native.children(raw,root) if item.kind==b'trak'):
        media=native.unique(native.children(raw,track),b'mdia')
        fields=native.children(raw,media)
        handler=native.body(raw,native.unique(fields,b'hdlr'))[8:12]
        medium=native.unique(fields,b'minf')
        table=native.unique(native.children(raw,medium),b'stbl')
        kinds=VIDEO_TABLES if handler==b'vide' else AUDIO_TABLES
        elements=native.children(raw,table)
        require(tuple(row.kind for row in elements)==kinds,'SeaBed film exceeds its qualified AVC/AAC table shape')
        desc=native.body(raw,native.unique(elements,b'stsd'))
        require(len(desc)>=16 and desc[:8]==pack('>II',0,1) and desc[12:16]==(b'avc1' if handler==b'vide' else b'mp4a'),
                'SeaBed film has an unsupported sample description')
        views.append(native.Lane((track,media,medium,table),handler,elements))
    require([track.header for track in views]==([b'vide'] if donor else [b'vide',b'soun']),
            'SeaBed prepared group must have video only, and stock requires original AAC')
    counts=tuple(native.words(raw,track,b'stsz') for track in views)
    offsets=tuple(native.words(raw,track,b'stco') for track in views)
    spans=tuple(native.positions(raw,track,sizes,chunks,mdat) for track,sizes,chunks in zip(views,counts,offsets,strict=True))
    native.require_media_order(spans)
    pictures=STOP-FIRST if donor else PICTURES
    require(tuple(map(len,counts))==((pictures,) if donor else (pictures,AUDIO)),'Unexpected SeaBed sample count')
    mdhd=native.body(raw,native.unique(native.children(raw,views[0].tree[1]),b'mdhd'))
    require(len(mdhd)>=24 and mdhd[:4]==bytes(4) and unpack_from('>I',mdhd,12)[0]==30000,
            'SeaBed AVC uses the exact 30,000 Hz native clock')
    require(native.expanded(raw,views[0],b'stts',pictures)==(1001,)*pictures,'Unexpected SeaBed AVC packet timing')
    sync=tuple(n-1 for n in native.words(raw,views[0],b'stss'))
    require(sync==tuple(sorted(set(sync))) and sync[0]==0 and sync[-1]<pictures,'Invalid SeaBed AVC sync table')
    require(sync==(0,) if donor else tuple(n for n in sync if FIRST<=n<=STOP)==(FIRST,STOP),
            'SeaBed prepared film crosses the admitted closed GOP')
    return Lanes(mdat,moov,raw,root,tuple(views),counts,offsets,spans,sync)


def admitted_packet(data, first, *, strip_metadata=False):
    kept=[]
    pos=0
    count=0
    while pos<len(data):
        require(len(data)-pos>=5 and count<64,'SeaBed AVC packet contains a malformed NAL list')
        extent=unpack_from('>I',data,pos)[0]
        end=pos+4+extent
        require(extent>0 and end<=len(data),'SeaBed AVC packet contains a truncated NAL')
        count+=1
        kind=data[pos+4]&31
        if kind==6 and strip_metadata:
            require(extent<=64*1024,'SeaBed AVC donor metadata is too large','limit')
        else:
            kept.append(data[pos:end])
        pos=end
    packet=b''.join(kept)
    native.avc_sample(packet,first)
    return packet


def packets(handle, info, *, donor=False):
    first,last=(0,STOP-FIRST) if donor else (FIRST,STOP)
    rows=tuple(admitted_packet(at(handle,start,end-start),n==0,strip_metadata=donor)
               for n,(start,end) in enumerate(info.spans[0][first:last]))
    require(sum(map(len,rows))<=DONOR_MAX,'SeaBed prepared GOP exceeds its native budget','limit')
    return rows


class IndexWriter:
    def __init__(self, source):
        self.source=source
        self.sections=[]

    def copy(self, begin, end):
        self.sections.append(self.source[begin:end])

    def table(self, _atom, data):
        self.sections.append(data)


def projection(stock, info, replacement):
    slots=info.spans[0][FIRST:STOP]
    require(len(slots)==len(replacement)==STOP-FIRST,'SeaBed video edit group is not complete')
    ends=[end for _,end in slots]
    displacement=[0]
    for sub,(begin,end) in zip(replacement,slots,strict=True):
        displacement.append(displacement[-1]+len(sub)-(end-begin))

    def shift(position):
        finished=bisect_right(ends,position)
        require(finished==len(slots) or position<=slots[finished][0],'SeaBed native offset points into an edited AVC sample')
        return position+displacement[finished]

    require(sum(len(value) for value in replacement)<=DONOR_MAX,'SeaBed GOP exceeds its aggregate limit','limit')
    # Confirm that each boundary becomes a shifted stock extent. In particular,
    # no AAC sample may be split by an edited video sample or moved independently.
    for begin,end in info.spans[1]:
        require(shift(end)-shift(begin)==end-begin,'SeaBed prepared group would disturb original AAC')
    picture_sizes=(*info.sizes[0][:FIRST],*map(len,replacement),*info.sizes[0][STOP:])
    replacements={native.unique(info.tracks[0].tables,b'stsz').start:
                  native.packed_table(b'stsz',bytes(4),[(size,) for size in picture_sizes],'>I')}
    for track,chunks in zip(info.tracks,info.chunks,strict=True):
        replacements[native.unique(track.tables,b'stco').start]=native.packed_table(
                    b'stco',b'',[(shift(offset),) for offset in chunks],'>I')
    index=IndexWriter(info.raw)
    native.index_composition(index,info.raw,info.root,replacements)
    revised_index=b''.join(index.sections)
    require(len(revised_index)==len(info.raw),'SeaBed index changed its fixed native extent')
    sections=[(0,info.media.start),pack('>I4s',info.media.end-info.media.start+displacement[-1],b'mdat')]
    cursor=info.media.start+8
    for (begin,end),sub in zip(slots,replacement,strict=True):
        sections.extend(((cursor,begin),sub))
        cursor=end
    sections.extend(((cursor,info.media.end),revised_index))
    require(any(at(stock,b,e-b)!=target for (b,e),target in zip(slots,replacement,strict=True)),
            'Prepared SeaBed ending contains no new video data')
    return tuple(sections)


def build(stock, donor, output, checkpoint):
    info=inspect(stock)
    sections=projection(stock,info,packets(donor,inspect(donor,donor=True),donor=True))
    for span in sections:
        checkpoint()
        if type(span) is bytes:
            output.write(span)
            continue
        begin,end=span
        for offset in range(begin,end,1024**2):
            checkpoint()
            output.write(at(stock,offset,min(1024**2,end-offset)))


def validate(stock, target, checkpoint):
    expected=projection(stock,inspect(stock),packets(target,inspect(target)))
    copies=[]
    cursor=0
    for span in expected:
        checkpoint()
        if type(span) is bytes:
            require(at(target,cursor,len(span))==span,'SeaBed output bytes differ from the exact native projection')
            cursor+=len(span)
            continue
        begin,end=span
        if begin!=end:
            copies.append((begin,cursor,end-begin))
        cursor+=end-begin
    require(target.seek(0,2)==cursor,'Unexpected SeaBed output extent')
    return tuple(copies)
