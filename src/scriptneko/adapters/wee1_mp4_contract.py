# SPDX-License-Identifier: GPL-3.0-only
"""Exact WEE1 MP4 stock windows and independent native table verification."""
from bisect import bisect_right
from dataclasses import dataclass
from hashlib import sha256
from itertools import groupby
from struct import pack, unpack_from

from scriptneko.adapters import dacapo3r_variable_mp4 as mp4


PROFILE = ('profile_wee1_hd_graphics:windows-269250-hd-en-prepared-authored-movies-v9', '1.9.0')
DEFAULT = ('profile_wee1_hd_graphics:windows-269250-hd-backlog-and-startup-banner-v8', '1.8.0')
PREFIX = 'WEE1 HD/WEE1_Data/StreamingAssets/'
UPLOAD = 'scriptneko-wee1-hd'
MIB = 1024**2


@dataclass(frozen=True)
class Slot:
    size: int
    pin: str
    windows: tuple[tuple[int, int], ...]
    pictures: int
    audio: int
    width: int
    height: int
    clock: str


SLOTS = {
    PREFIX + 'op.mp4': Slot(77397798, 'e485a74e371971f1bd8d2759a6b62388f25b79ea3f5c618d9aad03e5f5c03aeb',
                           ((255,504),(504,591)),2462,4815,1280,720,'1/24000'),
    PREFIX + 'ed.mp4': Slot(49903191, 'fdcc4bc3c20f6e89199671d491daf792dd58485511834af2241e277b1fc30eed',
                           tuple((first,min(first+250,4291)) for first in range(0,4291,250)),
                           4291,6707,2560,1440,'1/15360'),
}


@dataclass(frozen=True)
class Projection:
    padding_start: int
    copies: tuple[tuple[int, int, int], ...]
    changed_packets: int
    zero_padding: bool


require = mp4.require


def avc_sample(raw, key_frame):
    offset, types = 0,[]
    while offset < len(raw):
        require(len(raw)-offset >= 5 and len(types)<64,'Invalid WEE1 length-prefixed AVC sample')
        size, = unpack_from('>I',raw,offset)
        offset += 4
        require(0<size<=len(raw)-offset and not raw[offset]&128,'Invalid WEE1 AVC NAL span')
        kind=raw[offset]&31
        require(kind in (1,5,6) and (kind!=6 or size<=16*1024),'Unexpected WEE1 AVC NAL type or metadata')
        types.append(kind)
        offset+=size
    require((5 in types and 1 not in types) if key_frame else (1 in types and 5 not in types),
            'WEE1 picture changes its original sync sample class')


def projection(stock, edited, slot, checkpoint, *, normalized=False):
    require(len(stock)==slot.size==len(edited),'Expected an exact fixed-length WEE1 movie','limit')
    require(sha256(stock).hexdigest()==slot.pin,'The original WEE1 movie fingerprint differs','lineage')
    stock_atoms, candidate_atoms = (mp4.atoms(raw,0,len(raw)) for raw in (stock,edited))
    structure = [b'ftyp',b'free',b'mdat',b'moov']
    require([a.kind for a in stock_atoms]==structure and [a.kind for a in candidate_atoms]==[*structure,b'free'],
            'Unexpected WEE1 MP4 top-level box structure')
    old_mdat, old_index = stock_atoms[2:]
    new_mdat, new_index, padding = candidate_atoms[2:]
    old_tracks, new_tracks = mp4.tracks(stock,old_index),mp4.tracks(edited,new_index)
    old_sizes,new_sizes = ([mp4.words(raw,lane,b'stsz') for lane in tracks]
                           for raw,tracks in ((stock,old_tracks),(edited,new_tracks)))
    old_offsets,new_offsets = ([mp4.words(raw,lane,b'stco') for lane in tracks]
                               for raw,tracks in ((stock,old_tracks),(edited,new_tracks)))
    old_spans,new_spans = ([mp4.positions(raw,lane,sizes,offsets,media)
                           for lane,sizes,offsets in zip(tracks,counts,chunks,strict=True)]
                          for raw,tracks,counts,chunks,media in ((stock,old_tracks,old_sizes,old_offsets,old_mdat),
                                                                 (edited,new_tracks,new_sizes,new_offsets,new_mdat)))
    mp4.require_media_order(old_spans)
    mp4.require_media_order(new_spans)
    require(tuple(map(len,old_sizes))==tuple(map(len,new_sizes))==(slot.pictures,slot.audio)
            and old_sizes[1]==new_sizes[1],'WEE1 sample count or audio sample size changed')
    durations=mp4.expanded(stock,old_tracks[0],b'stts',slot.pictures)
    old_ctts,new_ctts=(mp4.expanded(raw,tracks[0],b'ctts',slot.pictures)
                       for raw,tracks in ((stock,old_tracks),(edited,new_tracks)))
    syncs=tuple(key-1 for key in mp4.words(stock,old_tracks[0],b'stss'))
    require(syncs==tuple(sorted(set(syncs))) and all(tick>0 for tick in durations),'Invalid original WEE1 video index')
    groups=tuple(zip(syncs,(*syncs[1:],slot.pictures),strict=True))
    require(all(window in groups for window in slot.windows),'WEE1 selector is not a closed stock GOP')
    selected={i for start,stop in slot.windows for i in range(start,stop)}
    require(all(old_ctts[i]==new_ctts[i] and old_sizes[0][i]==new_sizes[0][i]
                for i in range(slot.pictures) if i not in selected),'WEE1 changed sample size or time outside the window')
    positions=[0]
    for tick in durations:
        positions.append(positions[-1]+tick)
    presentation = [[pos+order for pos,order in zip(positions[:-1],values,strict=True)]
                    for values in (old_ctts,new_ctts)]
    for start,stop in slot.windows:
        a,b=(sorted(t[start:stop]) for t in presentation)
        require(a==b and len(set(a))==stop-start,'WEE1 changed the presentation times of a closed GOP')

    adjustments=[]
    changed=0
    offsets=[0]
    for index, (before, after) in enumerate(zip(old_spans[0],new_spans[0],strict=True)):
        if index not in selected:
            continue
        checkpoint()
        start,end=before
        first,last=after
        sample=edited[first:last]
        avc_sample(sample,index in syncs)
        changed += stock[start:end]!=sample
        require(not adjustments or adjustments[-1][1]<=start,'WEE1 edited packets are physically out of order')
        adjustments.append((start,end,first,sample))
        offsets.append(offsets[-1]+len(sample)-(end-start))
    require(changed>0 and offsets[-1]<0,'Prepared WEE1 movie needs changed pictures and bounded trailing padding')
    ends=[row[1] for row in adjustments]

    def relocate(value):
        count=bisect_right(ends,value)
        require(count==len(ends) or value<=adjustments[count][0],'A WEE1 chunk begins inside a changed sample')
        return value+offsets[count]

    mapped=[tuple(map(relocate,values)) for values in old_offsets]
    require(mapped==new_offsets,'WEE1 sample offset patch is not canonical')
    for old,new in zip(old_spans[1],new_spans[1],strict=True):
        require(new==(relocate(old[0]),relocate(old[1])),'WEE1 audio samples were displaced unpredictably')

    tables = {mp4.unique(old_tracks[0].tables,b'stsz').start:
              mp4.packed_table(b'stsz',pack('>I',0),[(size,) for size in new_sizes[0]],'>I'),
              mp4.unique(old_tracks[0].tables,b'ctts').start:
              mp4.packed_table(b'ctts',b'',[(sum(1 for _ in same),tick) for tick,same in groupby(new_ctts)],'>II')}
    for lane, values in zip(old_tracks,mapped,strict=True):
        tables[mp4.unique(lane.tables,b'stco').start] = mp4.packed_table(b'stco',b'',[(x,) for x in values],'>I')

    compare=mp4.Exact(stock,edited,checkpoint)
    compare.copy(0,old_mdat.start)
    compare.expect(pack('>I4s',old_mdat.end-old_mdat.start+offsets[-1],b'mdat'),'WEE1 media box extent changed')
    boundary=old_mdat.start+8
    for start,end,target,payload in adjustments:
        compare.copy(boundary,start)
        require(compare.cursor==target,'WEE1 changed sample is at a noncanonical byte offset')
        if stock[start:end]==payload:
            compare.copy(start,end)
        else:
            compare.expect(payload,'WEE1 changed sample lies outside its indexed extent')
        boundary=end
    compare.copy(boundary,old_mdat.end)
    mp4.index_composition(compare,stock,old_index,tables)
    require(compare.cursor==padding.start and padding.end==len(stock),'Invalid WEE1 trailing free box')
    compare.expect(pack('>I4s',padding.end-padding.start,b'free'),'Invalid WEE1 trailing free box header')
    at=compare.cursor
    require(at==padding.start+8 and len(stock)-at>=8,'Invalid WEE1 trailing free payload extent')
    if normalized:
        compare.copy(at,len(stock))
    else:
        for start in range(at,len(stock),MIB):
            checkpoint()
            width=min(MIB,len(stock)-start)
            compare.expect(bytes(width),'Prepared WEE1 may only provide zero-filled trailing padding')
    require(compare.cursor==len(stock),'Extra bytes follow WEE1 prepared movie')
    return Projection(at,tuple(compare.ranges),changed,not normalized)
