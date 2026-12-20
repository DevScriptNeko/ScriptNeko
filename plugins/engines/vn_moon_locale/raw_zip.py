# SPDX-License-Identifier: GPL-3.0-only
"""Preserve local ZIP records and metadata while changing selected plain lang.dat entries."""

from dataclasses import dataclass
from struct import Struct, pack_into, unpack_from
from zlib import compress, crc32

from .zip_locale import MAX_SOURCE, archive, fail


END = Struct('<4s4H2IH')
CENTRAL = Struct('<4s6H3I5H2I')
LOCAL = Struct('<4s5H3I2H')
RECORD_TAIL = b'PK\x05\x06'


@dataclass(frozen=True)
class Record:
    name: str
    compression: int
    local_at: int
    data_at: int
    end: int
    directory: bytes


def layout(raw):
    rows = []
    with archive(raw) as (reader, entries):
        size = len(raw)
        terminal = size - END.size - len(reader.comment)
        if terminal < 0:
            fail('zip','Missing ZIP central directory terminator')
        sig,disk,index_disk,here,total,bytes_written,begin,comment_len = END.unpack_from(raw,terminal)
        if (sig!=RECORD_TAIL or disk or index_disk or total!=len(entries) or here!=total
                or comment_len!=len(reader.comment) or begin+bytes_written!=terminal):
            fail('variant','Expected a single plain ZIP directory and exact terminator')
        pos=begin
        for entry in entries:
            if pos+CENTRAL.size>terminal:
                fail('zip','ZIP directory record exceeds bounds')
            fields=CENTRAL.unpack_from(raw,pos)
            signature,_,_,flags,method,_,_,crc,packed,expanded,name_size,extras,comment,volume,_,_,start=fields
            end=pos+CENTRAL.size+name_size+extras+comment
            if (signature!=b'PK\x01\x02' or volume or flags!=entry.flag_bits or method!=entry.compress_type
                    or (crc,packed,expanded,start)!=(entry.CRC,entry.compress_size,entry.file_size,entry.header_offset)
                    or end>terminal or not 0<=start<=begin-LOCAL.size):
                fail('zip','Mismatched or out-of-bounds ZIP directory record')
            sig,_,local_flags,local_method,_,_,local_crc,csize,usize,nlength,xlength=LOCAL.unpack_from(raw,start)
            name_at=start+LOCAL.size
            data_at=name_at+nlength+xlength
            if (sig!=b'PK\x03\x04' or (local_flags,local_method,local_crc,csize,usize)!=(flags,method,crc,packed,expanded)
                    or data_at+packed>begin or name_size!=nlength
                    or raw[name_at:name_at+nlength]!=raw[pos+CENTRAL.size:pos+CENTRAL.size+name_size]):
                fail('zip','Corrupt or unsupported ZIP local record')
            rows.append(Record(entry.filename,method,start,data_at,data_at+packed,raw[pos:end]))
            pos=end
        if pos!=terminal:
            fail('zip','Unexpected trailing central directory records')
        local_order=sorted(rows,key=lambda row:row.local_at)
        last=0
        for row in local_order:
            if row.local_at!=last:
                fail('variant','Expected contiguous, nonoverlapping plain ZIP local records')
            last=row.end
        if last!=begin:
            fail('variant','Unexpected extra bytes before the central directory')
    return tuple(rows),tuple(local_order),raw[terminal:]


def rebuild(raw, changes):
    if not changes:
        return raw
    directory,local,footer=layout(raw)
    if not changes.keys()<={row.name for row in directory}:
        fail('zip','ZIP replacements include a missing entry')
    result=bytearray()
    new_headers={}
    for row in local:
        directory_header=bytearray(row.directory)
        pack_into('<I',directory_header,42,len(result))
        if row.name in changes:
            payload=changes[row.name]
            packed=payload if row.compression==0 else compress(payload,level=6,wbits=-15)
            details=crc32(payload),len(packed),len(payload)
            local_header=bytearray(raw[row.local_at:row.data_at])
            pack_into('<III',local_header,14,*details)
            pack_into('<III',directory_header,16,*details)
            result.extend(local_header)
            result.extend(packed)
        else:
            result.extend(raw[row.local_at:row.end])
        new_headers[row.name]=directory_header
    start=len(result)
    for row in directory:
        result.extend(new_headers[row.name])
    tail=bytearray(footer)
    pack_into('<II',tail,12,len(result)-start,start)
    result.extend(tail)
    if len(result)>MAX_SOURCE:
        fail('limit','ZIP rebuild exceeds the archive budget')
    return bytes(result)


def preserved_spans(original, revised):
    before,start,_=layout(original)
    _,fresh,_=layout(revised)
    source={row.name:row for row in before}
    if [row.name for row in start]!=[row.name for row in fresh]:
        fail('variant','Native ZIP local record order changed')
    ranges=[]
    for row in fresh:
        old=source[row.name]
        count=row.end-row.local_at
        if original[old.local_at:old.end]!=revised[row.local_at:row.end]:
            continue
        if ranges and ranges[-1][0]+ranges[-1][2]==old.local_at and ranges[-1][1]+ranges[-1][2]==row.local_at:
            previous, position, amount=ranges[-1]
            ranges[-1]=(previous,position,amount+count)
        else:
            ranges.append((old.local_at,row.local_at,count))
    return tuple(ranges)
