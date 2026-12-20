# SPDX-License-Identifier: GPL-3.0-only
"""Rebuild the witnessed plain FPAC extent table while preserving all other bytes."""

from dataclasses import dataclass
from io import BytesIO
from struct import pack_into

from scriptneko.game_patches import fpac_delta_layout as native


RUN=4*1024**2
MAX_REPLACEMENT_BYTES=128*1024**2
MAX_ARCHIVE_BYTES=16*1024**3
SHORT_READ='Incomplete FPAC source span'


@dataclass(frozen=True)
class RebuildStats:
    original_directory_sha256: str
    member_count: int
    output_size: int


def transfer(source, destination, offset, count):
    source.seek(offset)
    left=count
    while left:
        expected=min(RUN,left)
        raw=source.read(expected)
        if len(raw)!=expected:
            raise ValueError(SHORT_READ)
        if destination.write(raw)!=expected:
            raise ValueError('Incomplete FPAC output write')
        left-=expected


def rebuild(source, destination, extent, replacements):
    return rebuild_streams(source, destination, extent,
                           {name: BytesIO(raw) for name, raw in replacements.items()})


def rebuild_streams(source, destination, extent, replacements, *, max_replacement_bytes=MAX_REPLACEMENT_BYTES):
    source.seek(0)
    members,origin,pin=native.directory(source,extent)
    writable={row.name for row in members if row.length}
    if set(replacements)-writable:
        raise ValueError('FPAC replacement requires a materialized existing member')
    lengths={}
    for name, replacement in replacements.items():
        if replacement is source or replacement is destination:
            raise ValueError('FPAC replacement must use a distinct stream')
        length=replacement.seek(0,2)
        if not 0<length<=max_replacement_bytes:
            raise ValueError('FPAC replacement is empty or too large')
        lengths[name]=length
    source.seek(0)
    index=bytearray(native.read_index(source,origin))
    data=sorted((row for row in members if row.length),key=lambda row:row.offset)
    old_cursor,new_cursor=origin,origin
    changes={}
    anchors={origin:origin}
    for row in data:
        gap=row.offset-old_cursor
        new_cursor+=gap
        wanted=lengths.get(row.name,row.length)
        changes[row.name]=(wanted,new_cursor)
        anchors[row.offset]=new_cursor
        new_cursor+=wanted
        old_cursor=row.offset+row.length
        anchors[old_cursor]=new_cursor
    total=new_cursor+extent-old_cursor
    if total>MAX_ARCHIVE_BYTES:
        raise ValueError('Regenerated FPAC archive exceeds its byte limit')
    anchors[extent]=total
    for ordinal,row in enumerate(members):
        size, position=changes[row.name] if row.length else (0,anchors[row.offset])
        # Only the byte extent and body pointer are regenerated. Names and key order remain unchanged.
        pack_into('<QQ',index,native.HEADER.size+ordinal*native.RECORD.size+16,size,position)
    transfer(BytesIO(index),destination,0,origin)
    cursor=origin
    for row in data:
        transfer(source,destination,cursor,row.offset-cursor)
        replacement=replacements.get(row.name)
        if replacement is None:
            transfer(source,destination,row.offset,row.length)
        else:
            transfer(replacement,destination,0,lengths[row.name])
        cursor=row.offset+row.length
    transfer(source,destination,cursor,extent-cursor)
    if destination.tell()!=total:
        raise ValueError('FPAC output length differs from its regenerated directory')
    return RebuildStats(pin,len(members),total)
