# SPDX-License-Identifier: GPL-3.0-only
"""Pinned Sucker for Love TXTR16. Keep final AUDO records byte-identical."""
import struct
from . import display
from collections.abc import Mapping
from hashlib import sha256
from scriptneko.sdk import ArchiveIndex,ArchiveMember
from .qoi import require,header,native,LIMIT

ACFG={'variant':'sfl-form-txtr16-audo897-v1'}
TX=47619968
START=47620992
TABLE=47620164
COUNT=46
AUDIO=897
MAX_SIZE=2**31-1
PREFIX='00a4f7378f6f3cd56ab3604f2f489b8d95b33e461036a5f352079278bbe1aae5'
GEOMETRY='c98a7555bc2af19d6cc142cdef45c4c3014433d0548453de00f8f839ee931647'
SAMPLES='8b132176ccea45e166fb43cf2bae61e64e480d49aaba683114222712cc9b7eae'
OFFSETS='525a6944516be911547627f1c4ece8d0ffb755bd64325887aade3087739f2eb1'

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
    codec_id='vn_sfl:txtr16'
    version='1.0.0'
    can_write=True
    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==ACFG,'Choose the 46-page TXTR16 profile')

    def metadata(self,source,config):
        self.validate_config(config)
        total=size(source)
        require(START<total<=MAX_SIZE and read(source,0,8)==struct.pack('<4sI',b'FORM',total-8),'Unexpected FORM size')
        meta=read(source,TX,START-TX)
        tag,n,count=struct.unpack_from('<4sII',meta)
        end=TX+8+n
        require(tag==b'TXTR' and count==COUNT and START<end<total and not end%16,'Unexpected TXTR')
        pointers=struct.unpack_from('<46I',meta,12)
        require(pointers==tuple(TABLE+i*16 for i in range(COUNT)) and not any(meta[TABLE-TX+16*COUNT:]),'Unexpected TXTR table')
        records=[];shape=sha256();pos=START
        for ptr in pointers:
            flags,reserved,n,offset=struct.unpack_from('<4I',meta,ptr-TX)
            require(offset==align(pos,128) and 12<n<=LIMIT and offset+n<=end,'Invalid atlas extent')
            require(not any(read(source,pos,offset-pos)),'Unexpected inter-page bytes')
            head=read(source,offset,12)
            header(head)
            shape.update(struct.pack('<II',flags,reserved)+head[:8])
            records.append((offset,n,head[:8]))
            pos=offset+n
        require(align(pos,16)==end and not any(read(source,pos,end-pos)) and shape.hexdigest()==GEOMETRY,'Unexpected atlas shape')
        sound=read(source,end,12+4*AUDIO)
        require(struct.unpack_from('<4sII',sound)==(b'AUDO',879182846,AUDIO),'Unexpected AUDO header')
        offsets=struct.unpack_from('<897I',sound,12)
        start=end+len(sound)
        require(total-start==879179254 and all(start<=p<total for p in offsets),'Invalid audio boundary')
        require(sha256(struct.pack('<897I',*(p-start for p in offsets))).hexdigest()==OFFSETS,'Audio records differ')
        return total,meta,tuple(records),end,offsets

    def inspect(self,source,config):
        total,meta,records,end,offsets=self.metadata(source,config)
        members=tuple(ArchiveMember(f'atlas-{i:02d}',f'textures/{i:02d}.2zoq',n,(o,h)) for i,(o,n,h) in enumerate(records))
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
            struct.pack_into('<II',table,TABLE-TX+i*16+8,n,pos)
            plans.append((stream,offset,n,pos,copy(stream,offset,n)))
            pos+=n
        new_end=align(pos,16)
        delta=new_end-end
        require(0<total+delta<=MAX_SIZE,'Output exceeds reviewed FORM budget')
        struct.pack_into('<I',table,4,new_end-TX-8)
        before=read(source,display.BASE,display.SIZE)
        newtext=before
        if 'native-text' in replacements:
            stream=replacements['native-text']
            distinct(stream,source);distinct(stream,output)
            require(size(stream)==display.SIZE,'Wrong native string table length')
            newtext=read(stream,0,display.SIZE)
            fmt=display.Display()
            cfg=dict(display.SCFG,source_names=display.SOURCE_NAMES)
            fmt.parse(before,cfg)
            fmt.parse(newtext,cfg)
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
        emit(output,struct.pack('<897I',*(p+delta for p in offsets)))
        start=end+12+AUDIO*4
        require(copy(source,start,total-start,output)==SAMPLES,'Unexpected native audio payload')
        self.checked(source,index,config)
