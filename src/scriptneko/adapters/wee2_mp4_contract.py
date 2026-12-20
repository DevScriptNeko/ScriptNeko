# SPDX-License-Identifier: GPL-3.0-only
"""Guard the two exact WEE2 HD prepared MP4 carriers before host dispatch."""
from bisect import bisect_right
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
from struct import pack, unpack_from

from scriptneko.adapters import dacapo3r_variable_mp4 as mp4
from scriptneko.adapters import wee1_mp4_contract as fixed


PROFILE = ('profile_wee2_hd_graphics:windows-368160-hd-en-selective-prepared-avc-v9','1.9.0')
DEFAULT = ('profile_wee2_hd_graphics:windows-368160-hd-backlog-and-launcher-v8','1.8.0')
PREFIX = 'WEE2 HD/WEE2_Data/StreamingAssets/'
UPLOAD = 'scriptneko-wee2-hd'
OPENING, ENDING = (PREFIX + name for name in ('op.mp4','ed.mp4'))
MIB = 1024**2
ED_MIN, ED_MAX = MIB, 192*MIB
require = mp4.require


SLOTS = {
    OPENING: fixed.Slot(58308575,'e6579fc100de7fdd406f34f5a323e7fcf313b3a8806d4e562ea1395e60acae1e',
                        ((135,235),(235,357),(1681,1889)),1889,3695,1280,720,'1/24000'),
    ENDING: fixed.Slot(151472403,'b734b6f2f5afa448abb21a4718fce842dac2a65800c26abcb7cc1fc1134c9bb6',
                       tuple((start,start+30) for start in range(1,3241,30)),3534,5524,2560,1440,'1/30000'),
}


@dataclass(frozen=True)
class Projection:
    padding_start: int | None
    copies: tuple[tuple[int,int,int], ...]
    changed_packets: int
    changed_windows: tuple[tuple[int,int], ...]


def accepts_size(name, size):
    return type(size) is int and ((name == OPENING and size == SLOTS[OPENING].size)
                                   or (name == ENDING and ED_MIN <= size <= ED_MAX))


def front_boxes(raw):
    start = 0
    for kind, limit in ((b'ftyp',1024),(b'moov',mp4.MAX_INDEX),(b'uuid',MIB)):
        require(len(raw)-start>=8,'Incomplete WEE2 front index')
        size,actual = unpack_from('>I4s',raw,start)
        require(actual==kind and 8<=size<=min(limit,len(raw)-start),'Invalid WEE2 front-index atom')
        yield mp4.Atom(kind,start,start+size)
        start += size
    require(len(raw)-start>=16,'Incomplete WEE2 extended media box')
    mode,kind,size = unpack_from('>I4sQ',raw,start)
    require(mode==1 and kind==b'mdat' and len(raw)-start==size,'Invalid WEE2 extended media extent')
    # Shared MP4 helpers expect an eight-byte header. This slice starts after all 16 native bytes.
    yield mp4.Atom(kind,start+8,len(raw))


def lane_tables(raw, tracks, media):
    sizes = tuple(mp4.words(raw,lane,b'stsz') for lane in tracks)
    offsets = tuple(mp4.words(raw,lane,b'stco') for lane in tracks)
    spans = tuple(mp4.positions(raw,lane,count,chunk,media)
                  for lane,count,chunk in zip(tracks,sizes,offsets,strict=True))
    mp4.require_media_order(spans)
    return sizes, offsets, spans


def ending_tracks(raw, movie_index):
    verified = []
    expected = ((b'vide',(b'stsd',b'stts',b'stss',b'sdtp',b'stsc',b'stsz',b'stco',b'ctts'),b'avc1'),
                (b'soun',(b'stsd',b'stts',b'stsc',b'stsz',b'stco'),b'mp4a'))
    lanes = [atom for atom in mp4.children(raw,movie_index) if atom.kind==b'trak']
    require(len(lanes)==len(expected),'Expected one WEE2 ending video and audio track')
    for track,(kind,table_kinds,tag) in zip(lanes,expected,strict=True):
        media = mp4.unique(mp4.children(raw,track),b'mdia')
        fields = mp4.children(raw,media)
        handler = mp4.body(raw,mp4.unique(fields,b'hdlr'))
        require(len(handler)>=12 and handler[8:12]==kind,'Unexpected WEE2 ending track handler')
        medium = mp4.unique(fields,b'minf')
        index = mp4.unique(mp4.children(raw,medium),b'stbl')
        tables = mp4.children(raw,index)
        require(tuple(table.kind for table in tables)==table_kinds,'Unexpected WEE2 ending sample tables')
        codec = mp4.body(raw,mp4.unique(tables,b'stsd'))
        require(len(codec)>=16 and codec[:8]==pack('>II',0,1) and codec[12:16]==tag,
                'Unexpected WEE2 ending track codec')
        verified.append(mp4.Lane((track,media,medium,index),kind,tables))
    return tuple(verified)


def dependency_flags(raw, track, count):
    atom = mp4.unique(track.tables,b'sdtp')
    fields = mp4.body(raw,atom)
    require(len(fields)==4+count and fields[:4]==b'\0'*4 and all(row in (0,8) for row in fields[4:]),
            'The WEE2 native dependency table differs from its qualified flag family')
    return atom,fields[4:]


def dependency_flag(sample, key):
    fixed.avc_sample(sample,key)
    offset, refs = 0, set()
    while offset<len(sample):
        size = unpack_from('>I',sample,offset)[0]
        header = sample[offset+4]
        if header & 31 in (1,5):
            refs.add(bool(header & 96))
        offset += 4+size
    require(len(refs)==1 and (not key or True in refs),'Inconsistent WEE2 AVC picture reference flags')
    return 0 if True in refs else 8


def timing(raw, before, edited, after, slot):
    shifts = tuple(mp4.expanded(data,lane,b'ctts',slot.pictures) for data,lane in ((raw,before),(edited,after)))
    durations = mp4.expanded(raw,before,b'stts',slot.pictures)
    require(all(tick==1000 for tick in durations),'WEE2 ending has an unqualified native decode clock')
    sync = tuple(i-1 for i in mp4.words(raw,before,b'stss'))
    require(sync==tuple(sorted(set(sync))) and sync[0]==0 and sync[-1]<slot.pictures,
            'Invalid WEE2 ending stock sync table')
    groups = tuple(zip(sync,(*sync[1:],slot.pictures),strict=True))
    require(set(slot.windows)<=set(groups),'A WEE2 ending edit window crosses a stock GOP')
    for first,last in groups:
        if (first,last) not in slot.windows:
            require(shifts[0][first:last]==shifts[1][first:last],'A WEE2 ending timestamp changed outside the permitted GOPs')
            continue
        stamps = [sorted(index*1000+values[index] for index in range(first,last)) for values in shifts]
        require(stamps[0]==stamps[1] and len(set(stamps[0]))==last-first,
                'A WEE2 ending GOP changed its presentation clock')
    return frozenset(sync), shifts


def ending_projection(stock, edited, checkpoint):
    slot = SLOTS[ENDING]
    require(len(stock)==slot.size and accepts_size(ENDING,len(edited)),'WEE2 ending extent differs','limit')
    require(sha256(stock).hexdigest()==slot.pin,'WEE2 ending baseline differs','lineage')
    _, old_index, old_uuid, old_media = tuple(front_boxes(stock))
    _, new_index, _, new_media = tuple(front_boxes(edited))
    old, new = ending_tracks(stock,old_index), ending_tracks(edited,new_index)
    old_sizes, old_offsets, old_spans = lane_tables(stock,old,old_media)
    new_sizes, new_offsets, new_spans = lane_tables(edited,new,new_media)
    require(tuple(map(len,old_sizes))==tuple(map(len,new_sizes))==(slot.pictures,slot.audio)
            and old_sizes[1]==new_sizes[1],'The WEE2 ending physical sample counts or audio sizes changed')
    sync, (old_ctts,new_ctts) = timing(stock,old[0],edited,new[0],slot)
    dep_table,stock_flags = dependency_flags(stock,old[0],slot.pictures)
    _,new_flags = dependency_flags(edited,new[0],slot.pictures)
    expected_flags = bytearray(stock_flags)
    selected = {i for start,stop in slot.windows for i in range(start,stop)}
    require(all(old_sizes[0][i]==new_sizes[0][i] for i in range(slot.pictures) if i not in selected),
            'A WEE2 ending packet outside the permitted GOPs changed size')

    changes, changed_windows, shifts = [], [], [0]
    for first,last in slot.windows:
        group_changed = False
        for i in range(first,last):
            checkpoint()
            a,b = old_spans[0][i]
            c,d = new_spans[0][i]
            native = edited[c:d]
            different = stock[a:b] != native
            group_changed |= different or old_ctts[i] != new_ctts[i]
            if not different:
                continue
            expected_flags[i] = dependency_flag(native,i in sync)
            require(not changes or changes[-1][1]<=a,'WEE2 ending video offsets collapsed or reordered')
            changes.append((a,b,c,native))
            shifts.append(shifts[-1]+len(native)-(b-a))
        if group_changed:
            changed_windows.append((first,last))
    require(changes,'Prepared WEE2 ending contains no video edit')
    require(expected_flags==new_flags,'WEE2 sample dependency flags disagree with the selected AVC reference pictures')

    ends = [row[1] for row in changes]
    index_shift = (new_index.end-new_index.start)-(old_index.end-old_index.start)

    def relocate(value):
        seen = bisect_right(ends,value)
        require(seen==len(ends) or value<=changes[seen][0],'A WEE2 offset points inside an edited AVC packet')
        return value+index_shift+shifts[seen]

    relocated = tuple(tuple(map(relocate,values)) for values in old_offsets)
    require(relocated==new_offsets,'The WEE2 ending chunk offsets differ from the exact native layout')
    require(all(after==(relocate(before[0]),relocate(before[1]))
                for before,after in zip(old_spans[1],new_spans[1],strict=True)),
            'A WEE2 physical audio sample shifted outside the native layout')
    table = {mp4.unique(old[0].tables,b'stsz').start:
             mp4.packed_table(b'stsz',pack('>I',0),[(size,) for size in new_sizes[0]],'>I'),
             mp4.unique(old[0].tables,b'ctts').start:
             mp4.packed_table(b'ctts',b'',[(sum(1 for _ in run),offset) for offset,run in groupby(new_ctts)],'>II'),
             dep_table.start:pack('>I4sI',12+len(expected_flags),b'sdtp',0)+expected_flags}
    for lane, offsets in zip(old,relocated,strict=True):
        table[mp4.unique(lane.tables,b'stco').start] = mp4.packed_table(b'stco',b'',[(n,) for n in offsets],'>I')

    compare = mp4.Exact(stock,edited,checkpoint)
    compare.copy(0,old_index.start)
    mp4.index_composition(compare,stock,old_index,table)
    require(compare.cursor==new_index.end,'The WEE2 ending front index changed its canonical size')
    compare.copy(old_uuid.start,old_uuid.end)
    compare.expect(pack('>I4sQ',1,b'mdat',old_media.end-old_media.start+8+shifts[-1]),
                   'The WEE2 extended media size is not canonical')
    boundary = old_media.start+8
    for first,last,target,native in changes:
        compare.copy(boundary,first)
        require(compare.cursor==target,'A WEE2 ending video edit lies outside its indexed extent')
        compare.expect(native,'A WEE2 ending edited video packet differs')
        boundary = last
    compare.copy(boundary,old_media.end)
    require(compare.cursor==len(edited),'Unexpected bytes at the WEE2 ending media boundary')
    return Projection(None,tuple(compare.ranges),len(changes),tuple(changed_windows))


def projection(name, stock, edited, checkpoint, *, normalized=False):
    if name == OPENING:
        slot = SLOTS[OPENING]
        accepted = fixed.projection(stock,edited,slot,checkpoint,normalized=normalized)
        return Projection(accepted.padding_start,accepted.copies,accepted.changed_packets,slot.windows)
    require(name==ENDING,'Unknown WEE2 native movie slot')
    return ending_projection(stock,edited,checkpoint)
