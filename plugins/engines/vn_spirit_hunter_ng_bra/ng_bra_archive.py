# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded reader/writer for the four ordinary Deflate NG graphic BRA files."""
from dataclasses import dataclass
from hashlib import sha256
from struct import Struct, pack_into
from tempfile import TemporaryFile
from zlib import crc32, compressobj, decompressobj, error as DeflateError

from scriptneko.sdk import GameAssetError


HEADER=Struct('<4sIII')
ROW=Struct('<IIIIHHI')
MEMBER=Struct('<IIIHH')
MAX_ARCHIVE=650*1024**2
MAX_MEMBER=200*1024**2
CHUNK=1024*1024


@dataclass(frozen=True)
class Entry:
    key: str
    name: str
    offset: int
    packed: int
    native: int
    crc: int
    catalog_offset: int


@dataclass(frozen=True)
class State:
    digest: bytes
    header: bytes
    table_offset: int
    table: bytes
    entries: tuple[Entry, ...]


def stop(message):
    raise GameAssetError('variant',message)


def length(stream):
    stream.seek(0,2)
    return stream.tell()


def read(stream,count):
    if not 0<=count<=MAX_MEMBER:
        stop('NG graphic BRA range exceeds member budget')
    result=[]
    while count:
        block=stream.read(min(CHUNK,count))
        if type(block) is not bytes or not 0<len(block)<=min(CHUNK,count):
            stop('NG graphic BRA range is truncated')
        result.append(block)
        count-=len(block)
    return b''.join(result)


def copy(stream,begin,count,out=None):
    stream.seek(begin)
    digest=sha256()
    while count:
        block=read(stream,min(CHUNK,count))
        digest.update(block)
        if out is not None and out.write(block)!=len(block):
            stop('NG graphic BRA output stopped early')
        count-=len(block)
    return digest.digest()


def index(source, *, system=False):
    size=length(source)
    if not HEADER.size+ROW.size<size<=MAX_ARCHIVE:
        stop('NG graphic BRA size exceeds its admitted bounds')
    source.seek(0)
    header=read(source,HEADER.size)
    magic,version,table_at,amount=HEADER.unpack(header)
    if (magic,version)!=(b'PDA\0',2) or not HEADER.size<table_at<size or not 1<=amount<=1024 or size-table_at>512*1024:
        stop('Expected ordinary NG graphics PDA2 directory')
    source.seek(table_at)
    table=read(source,size-table_at)
    pos=0
    rows=[]
    names=set()
    for ordinal in range(amount):
        if pos+ROW.size>len(table):
            stop('NG graphic BRA directory is truncated')
        tag,crc,total,native,chars,flag,offset=ROW.unpack_from(table,pos)
        name_at=pos+ROW.size
        if flag!=32 or not 1<=chars<=128 or name_at+chars>len(table):
            stop('NG graphic BRA name or flag differs from the pinned graphic variant')
        field=table[name_at:name_at+chars].partition(b'\0')[0]
        admitted_suffixes = (b'.exg', b'.hed', b'.dat')
        if system:
            admitted_suffixes += (b'.dic', b'.exp', b'.fsb', b'.gpd', b'.lod', b'.tbl', b'.vsb')
        if not field or not field.isascii() or not field.lower().endswith(admitted_suffixes):
            stop('NG graphic BRA entry does not have an admitted graphics type')
        name=field.decode('ascii')
        if name in names or not MEMBER.size<total<=MAX_MEMBER or not 1<=native<=MAX_MEMBER or not HEADER.size<=offset<=table_at-total:
            stop('NG graphic BRA name or extent is inconsistent')
        source.seek(offset)
        header_native,header_pack,header_crc,mode,_=MEMBER.unpack(read(source,MEMBER.size))
        if (header_native,header_pack,header_crc,mode)!=(native,total-MEMBER.size,crc,6):
            stop('NG graphic BRA is not the ordinary unprotected Deflate variant')
        names.add(name)
        rows.append(Entry(f'entry-{ordinal:04}',name,offset,header_pack,native,crc,pos))
        pos=name_at+chars
    if pos!=len(table):
        stop('Unparsed bytes follow the NG graphic BRA directory')
    last=HEADER.size
    for entry in sorted(rows,key=lambda item:item.offset):
        if entry.offset!=last:
            stop('NG graphic BRA data members overlap or have unknown bytes between them')
        last=entry.offset+MEMBER.size+entry.packed
    source.seek(last)
    if table_at-last not in (0,2) or any(read(source,table_at-last)):
        stop('NG graphic BRA data has an unrecognized suffix')
    if system and (amount not in (88, 89) or names.intersection({"GL.exg", "event_script.dat",
            "table_tablepack.hed"}) != {"GL.exg", "event_script.dat", "table_tablepack.hed"}):
        stop('Expected the exact NG System graphic carrier inventory')
    return State(copy(source,0,size),header,table_at,table,tuple(rows))


def body(source,record):
    source.seek(record.offset+MEMBER.size)
    decoder=decompressobj(-15)
    try:
        raw=decoder.decompress(read(source,record.packed),record.native+1)
    except DeflateError as error:
        raise GameAssetError('variant','NG graphic BRA has invalid Deflate data') from error
    if len(raw)!=record.native or not decoder.eof or decoder.unused_data or crc32(raw)!=record.crc:
        stop('NG graphic BRA decoded length or CRC mismatch')
    return raw


def rebuild(source,snapshot,replacements,output, *, system=False):
    states={row.key:row for row in snapshot.entries}
    if set(replacements)-states.keys() or length(output) or output is source:
        stop('Invalid NG graphic BRA output or replacement key')
    if not replacements:
        copy(source,0,length(source),output)
        return
    with TemporaryFile(mode='w+b') as staged:
        staged.write(snapshot.header)
        table=bytearray(snapshot.table)
        tails=0
        expected={}
        for entry in sorted(snapshot.entries,key=lambda item:item.offset):
            start=staged.tell()
            tails=entry.offset+MEMBER.size+entry.packed
            if entry.key in replacements:
                value=replacements[entry.key]
                if type(value) is not bytes or len(value)!=entry.native:
                    stop('NG graphic member replacement changes native size')
                encoder=compressobj(6,8,-15)
                packed=encoder.compress(value)+encoder.flush()
                crc=crc32(value)
                source.seek(entry.offset)
                native_header=bytearray(read(source,MEMBER.size))
                pack_into('<II',native_header,4,len(packed),crc)
                staged.write(native_header)
                staged.write(packed)
                pack_into('<II',table,entry.catalog_offset+4,crc,MEMBER.size+len(packed))
                expected[entry.key]=sha256(value).digest()
            else:
                copy(source,entry.offset,MEMBER.size+entry.packed,staged)
            pack_into('<I',table,entry.catalog_offset+20,start)
        copy(source,tails,snapshot.table_offset-tails,staged)
        table_at=staged.tell()
        staged.write(table)
        header=bytearray(snapshot.header)
        pack_into('<I',header,8,table_at)
        staged.seek(0)
        staged.write(header)
        new=index(staged, system=system)
        if [e.name for e in new.entries]!=[e.name for e in snapshot.entries]:
            stop('NG graphic BRA rebuild changed the native member identities')
        for entry in new.entries:
            if entry.key in expected:
                if sha256(body(staged,entry)).digest()!=expected[entry.key]:
                    stop('NG graphic BRA edit failed fresh decompression readback')
            else:
                previous=states[entry.key]
                physical=MEMBER.size+entry.packed
                if previous.packed!=entry.packed or copy(source,previous.offset,physical)!=copy(staged,entry.offset,physical):
                    stop('NG graphic BRA rebuild changed an untouched physical member')
        if copy(source,0,length(source))!=snapshot.digest:
            stop('NG graphic BRA source changed during rewrite')
        copy(staged,0,length(staged),output)
