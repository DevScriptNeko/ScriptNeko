# SPDX-License-Identifier: GPL-3.0-only
"""Plain native Falcom FPAC directory and extent validation."""

from dataclasses import dataclass
from hashlib import sha256
from struct import Struct
from zlib import crc32


HEADER = Struct('<4sIII')
RECORD = Struct('<IIQQQ')


@dataclass(frozen=True)
class Member:
    name: str
    crc: int
    offset: int
    length: int


def directory(handle, extent):
    header=handle.read(HEADER.size)
    if len(header)!=HEADER.size:
        raise ValueError('Incomplete FPAC archive header')
    signature, count, origin, format_id=HEADER.unpack(header)
    end_records=HEADER.size+count*RECORD.size
    if signature!=b'FPAC' or format_id!=1 or not 0<count<=250_000 or not end_records<origin<=min(extent,32*1024**2):
        raise ValueError('FPAC directory layout outside the declared plain variant')
    block=read_index(handle,origin-HEADER.size)
    dict_at=end_records-HEADER.size
    names,previous, members=set(),None,[]
    for key,pad,nameptr,size,start in RECORD.iter_unpack(block[:dict_at]):
        pointer=nameptr-HEADER.size
        stop=block.find(b'\x00',pointer,min(len(block),pointer+1025))
        if not dict_at<=pointer<stop<len(block) or pad or not origin<=start<=start+size<=extent:
            raise ValueError('FPAC member record exceeds its directory or data extent')
        name=block[pointer:stop].decode('utf8',errors='strict')
        if '\\' in name or ':' in name or any(part in {'','.','..'} for part in name.split('/')) or name.casefold() in names:
            raise ValueError('Unsafe or conflicting FPAC logical member path')
        if key not in (crc32(block[pointer:stop]),crc32(block[pointer:stop]) ^ 0xffffffff):
            raise ValueError('FPAC pathname checksum does not match its explicit bytes')
        if previous is not None and key<previous:
            raise ValueError('Expected ascending native FPAC checksum index')
        previous=key
        names.add(name.casefold())
        members.append(Member(name,key,start,size))
    ordered=sorted((row for row in members if row.length),key=lambda row:row.offset)
    anchors={origin,extent}
    cursor=origin
    for row in ordered:
        if row.offset<cursor:
            raise ValueError('FPAC positive physical members overlap')
        cursor=row.offset+row.length
        anchors.update((row.offset,cursor))
    if any(row.offset not in anchors for row in members if not row.length):
        raise ValueError('A zero-length FPAC record is not at a native extent boundary')
    return members,origin,sha256(block).hexdigest()


def read_index(handle, length):
    parts=[]
    while length:
        count=min(length,4*1024**2)
        raw=handle.read(count)
        if len(raw)!=count:
            raise ValueError('Incomplete FPAC index')
        parts.append(raw)
        length-=count
    return b''.join(parts)

