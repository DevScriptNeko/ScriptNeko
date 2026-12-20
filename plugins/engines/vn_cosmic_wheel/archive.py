# SPDX-License-Identifier: GPL-3.0-only
"""Pinned The Cosmic Wheel Sisterhood TXTR28. Keep final AUDO records byte-identical."""
import struct
from . import display
from collections.abc import Mapping
from hashlib import sha256
from scriptneko.sdk import ArchiveIndex,ArchiveMember
from .qoi import require,header,native,LIMIT

ACFG={'variant':'cosmic-form-txtr28-audo169-v1'}
TX=3127424
START=3131904
TABLE=3127988
COUNT=138
AUDIO=169
MAX_SIZE=2**31-1
PREFIX='cac119116c5b002b1a34694c51bc26f3071b5641506111e8819d4f1f7969844e'
GEOMETRY='d655a6c05c7299ea39f4a4e679123bc39755c9f4b05c86bddadc517c1cf7b635'
SAMPLES='a9007905afcbbf335786ae0c9db40eae3614072821e6454dd9bcaa7f8a55f47d'
OFFSETS='2c02352547ff877360b91886984cf0dc0e84092ea9aff4d14f27ab18500fb655'

def size(f):
    pos=f.tell();f.seek(0,2);n=f.tell();f.seek(pos)
    return n

def read(f,pos,n):
    require(pos>=0 and 0<=n<=LIMIT,'Invalid bounded read')
    f.seek(pos);b=b"".join(f.read(min(1024**2,n-i)) for i in range(0,n,1024**2))
    require(type(b) is bytes and len(b)==n,'Truncated input')
    return b

def emit(out,b):
    require(out.write(b)==len(b),'Output rejected complete write')

def copy(f,pos,n,out=None):
    f.seek(pos)
    digest=sha256()
    while n:
        b=f.read(min(n,1024**2))
        require(type(b) is bytes and 0<len(b)<=n,'Short source stream')
        digest.update(b)
        if out is not None:emit(out,b)
        n-=len(b)
    return digest.hexdigest()

def distinct(a,b):
    require(a is not b,'Aliased streams')
    try:same=a.fileno()==b.fileno()
    except (AttributeError,OSError):return
    require(not same,'Aliased stream handles')

def align(n,granularity):return (n+granularity-1)//granularity*granularity

class Textures:
    api_version=1
    codec_id='vn_cosmic_wheel:txtr28'
    version='1.0.0'
    can_write=True
    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==ACFG,'Choose the 138-page TXTR28 profile')

    def metadata(self,source,config):
        self.validate_config(config)
        total=size(source)
        require(START<total<=MAX_SIZE and read(source,0,8)==struct.pack('<4sI',b'FORM',total-8),'Unexpected FORM size')
        meta=read(source,TX,START-TX)
        tag,n,count=struct.unpack_from('<4sII',meta)
        end=TX+8+n
        require(tag==b'TXTR' and count==COUNT and START<end<total and not end%16,'Unexpected TXTR')
        pointers=struct.unpack_from('<138I',meta,12)
        require(pointers==tuple(TABLE+i*28 for i in range(COUNT)) and not any(meta[TABLE-TX+28*COUNT:]),'Unexpected TXTR table')
        records=[];shape=sha256();pos=START
        for ptr in pointers:
            flags,reserved,n,w,h,group,offset=struct.unpack_from('<7I',meta,ptr-TX)
            require(offset==align(pos,128) and 16<n<=LIMIT and offset+n<=end,'Invalid atlas extent')
            require(not any(read(source,pos,offset-pos)),'Unexpected inter-page bytes')
            head=read(source,offset,16)
            require(header(head)==(w,h),'Texture descriptor dimensions differ')
            shape.update(struct.pack('<5I',flags,reserved,w,h,group)+head[:8])
            records.append((offset,n,head[:8]))
            pos=offset+n
        require(align(pos,16)==end and not any(read(source,pos,end-pos)) and shape.hexdigest()==GEOMETRY,'Unexpected atlas shape')
        sound=read(source,end,12+4*AUDIO)
        require(struct.unpack_from('<4sII',sound)==(b'AUDO',243905140,AUDIO),'Unexpected AUDO header')
        offsets=struct.unpack_from('<169I',sound,12)
        start=end+len(sound)
        require(total-start==243904460 and all(start<=p<total for p in offsets),'Invalid audio boundary')
        require(sha256(struct.pack('<169I',*(p-start for p in offsets))).hexdigest()==OFFSETS,'Audio records differ')
        return total,meta,tuple(records),end,offsets

    def inspect(self,source,config):
        total,meta,records,end,offsets=self.metadata(source,config)
        members=tuple(ArchiveMember(f'atlas-{i:03d}',f'textures/{i:03d}.2zoq',n,(o,h)) for i,(o,n,h) in enumerate(records))
        members+=(ArchiveMember("native-text","STRG.bin",display.SIZE,(display.BASE,b"")),)
        return ArchiveIndex(self.codec_id,members,(total,meta,records,end,offsets))

    def checked(self,source,index,config):
        other=self.inspect(source,config)
        require(type(index) is ArchiveIndex and index==other and index.state==other.state
                and all(a.state==b.state for a,b in zip(index.members,other.members)),'Stale TXTR snapshot')
        return other

    def read_member(self,source,index,key,output,config):
        idx=self.checked(source,index,config)
        distinct(source,output)
        require(type(key) is str and output.tell()==size(output)==0,'Expected a key and an empty stream')
        member=next((x for x in idx.members if x.key==key),None)
        require(member is not None,'Unknown texture key')
        copy(source,member.state[0],member.size,output)

    def rebuild(self,source,index,replacements,output,config):
        idx=self.checked(source,index,config)
        total,meta,records,end,offsets=idx.state
        distinct(source,output)
        require(output.tell()==size(output)==0 and isinstance(replacements,Mapping)
                and set(replacements)<={x.key for x in idx.members},'Invalid output or texture key')
        table=bytearray(meta)
        plans=[];pos=START
        for i,m in enumerate(idx.members[:-1]):
            stream=source
            offset,n,head=records[i]
            if m.key in replacements:
                stream=replacements[m.key]
                distinct(stream,source);distinct(stream,output)
                offset=0;n=size(stream)
                require(12<n<=LIMIT,'Invalid native image length')
                data=read(stream,0,n)
                require(data[:8]==head,'Cannot resize a native atlas')
                native(data)
            pos=align(pos,128)
            require(pos+n<MAX_SIZE,'Rebuilt image archive is too large')
            struct.pack_into('<I',table,TABLE-TX+i*28+8,n)
            struct.pack_into('<I',table,TABLE-TX+i*28+24,pos)
            plans.append((stream,offset,n,pos,copy(stream,offset,n)))
            pos+=n
        new_end=align(pos,16)
        delta=new_end-end
        require(0<total+delta<=MAX_SIZE,'Output exceeds reviewed FORM budget')
        struct.pack_into('<I',table,4,new_end-TX-8)
        newtext=read(source,display.BASE,display.SIZE)
        fmt=display.Display()
        fmt.parse(newtext,display.SCFG)
        if 'native-text' in replacements:
            stream=replacements['native-text']
            distinct(stream,source);distinct(stream,output)
            require(size(stream)==display.SIZE,'Wrong native string table length')
            newtext=read(stream,0,display.SIZE)
            fmt.parse(newtext,display.SCFG)
        emit(output,struct.pack('<4sI',b'FORM',total+delta-8))
        require(copy(source,8,display.BASE-8,output)==PREFIX,'Unexpected leading game chunks')
        emit(output,newtext)
        emit(output,bytes(table))
        pos=START
        for stream,offset,n,dst,digest in plans:
            emit(output,bytes(dst-pos))
            require(copy(stream,offset,n,output)==digest,'Texture changed during rebuild')
            pos=dst+n
        emit(output,bytes(new_end-pos))
        emit(output,read(source,end,12))
        emit(output,struct.pack('<169I',*(p+delta for p in offsets)))
        start=end+12+AUDIO*4
        require(copy(source,start,total-start,output)==SAMPLES,'Unexpected native audio payload')
        self.checked(source,index,config)
