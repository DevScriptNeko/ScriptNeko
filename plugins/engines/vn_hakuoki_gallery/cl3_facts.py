"""Bounded CL3 nested-file facts from the primary neptools format notes."""
from dataclasses import dataclass
import struct

MAX_CL3 = 64 * 1024 * 1024
MAX_FILES = 4096
MAX_DEPTH = 5

@dataclass(frozen=True)
class Nested:
    name: str
    offset: int
    size: int
    link_start: int
    link_count: int

def name_bytes(value):
    raw = bytes(value).split(b'\0',1)[0]
    if not raw or len(raw)>512:raise ValueError('invalid CL3 name')
    try:return raw.decode('ascii')
    except UnicodeError:return raw.decode('cp932')

def parse(raw):
    if not 0x18 <= len(raw) <= MAX_CL3 or bytes(raw[:3]) != b'CL3' or raw[3] not in (ord('L'),ord('B')):
        raise ValueError('invalid CL3 header')
    order = '<' if raw[3] == ord('L') else '>'
    field04, field08, count, section_off, field14 = struct.unpack_from(order+'IIIII',raw,4)
    if field04 != 0 or field08 != 3 or not 1<=count<=16 or section_off+count*0x50>len(raw):
        raise ValueError('invalid CL3 sections')
    sections={}
    for i in range(count):
        pos=section_off+i*0x50
        name=name_bytes(raw[pos:pos+0x20])
        amount,data_size,data_off=struct.unpack_from(order+'III',raw,pos+0x20)
        if name in sections or data_off+data_size>len(raw):raise ValueError('invalid CL3 section bounds')
        sections[name]=(amount,data_size,data_off)
    if 'FILE_COLLECTION' not in sections:raise ValueError('CL3 collection absent')
    amount,data_size,data_off=sections['FILE_COLLECTION']
    if not 1<=amount<=MAX_FILES or amount*0x230>data_size:raise ValueError('invalid CL3 file table')
    files=[]
    for i in range(amount):
        row=data_off+i*0x230
        name=name_bytes(raw[row:row+0x200])
        _,relative,size,link_start,link_count=struct.unpack_from(order+'IIIII',raw,row+0x200)
        if not size or relative+size>data_size or link_count>MAX_FILES:
            raise ValueError('invalid CL3 file bounds')
        files.append(Nested(name,data_off+relative,size,link_start,link_count))
    if 'FILE_LINK' in sections:
        count_links,size_links,off_links=sections['FILE_LINK']
        if size_links != count_links*0x20:raise ValueError('invalid CL3 link table')
        for file in files:
            if file.link_start+file.link_count>count_links:raise ValueError('invalid CL3 file link range')
    return sections,files

def walk(raw,depth=0,prefix=''):
    if depth>MAX_DEPTH:raise ValueError('CL3 nesting too deep')
    _,files=parse(raw)
    for file in files:
        path=f'{prefix}/{file.name}' if prefix else file.name
        payload=memoryview(raw)[file.offset:file.offset+file.size]
        if bytes(payload[:3])==b'CL3':
            yield from walk(payload,depth+1,path)
        else:
            yield path,payload,depth

def walk_offsets(raw,depth=0,prefix='',base=0):
    if depth>MAX_DEPTH:raise ValueError('CL3 nesting too deep')
    _,files=parse(raw)
    for file in files:
        path=f'{prefix}/{file.name}' if prefix else file.name
        payload=memoryview(raw)[file.offset:file.offset+file.size]
        absolute=base+file.offset
        if bytes(payload[:3])==b'CL3':
            yield from walk_offsets(payload,depth+1,path,absolute)
        else:
            yield path,absolute,file.size,depth

def replace_same_size(raw,path,replacement):
    for name,offset,size,depth in walk_offsets(raw):
        if name==path:
            if len(replacement)!=size:raise ValueError('CL3 replacement must retain native size')
            out=bytearray(raw)
            out[offset:offset+size]=replacement
            result=bytes(out)
            if [(n,s,d) for n,_,s,d in walk_offsets(result)] != [(n,s,d) for n,_,s,d in walk_offsets(raw)]:
                raise ValueError('CL3 index changed')
            return result
    raise ValueError('nested file not found')
