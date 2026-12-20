# SPDX-License-Identifier: GPL-3.0-only
"""Pinned Windows Unity v9 tables. Relocate revised objects after the original stream."""
import struct
from hashlib import sha256
from collections.abc import Mapping
from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError,FormatError
from .texture import shape,require,CAP,header
from . import text
from .layout import LAYOUT

MAX=1024**3

def size(src):
    pos=src.tell()
    src.seek(0,2);n=src.tell()
    src.seek(pos)
    return n

def read(src,offset,n):
    require(0<=n<=CAP and offset>=0,'Invalid stream range')
    src.seek(offset)
    data=b''.join(src.read(min(n-i,1048576)) for i in range(0,n,1048576))
    require(len(data)==n,'Truncated file')
    return data

def emit(output,data):
    for i in range(0,len(data),1048576):
        part=data[i:i+1048576]
        require(output.write(part)==len(part),'Truncated output')

def names(config):
    require(isinstance(config,Mapping) and set(config)=={'file'} and
            type(config['file'])is str and config['file'] in LAYOUT,'Choose a supported Unity v9 file')
    return LAYOUT[config['file']]

def patch(meta,base,total):
    if base:
        for i,k in ((27,0),(43,60),(47,60),(51,0),(105,112)):
            struct.pack_into('>I',meta,i,total-k)
    struct.pack_into('>I',meta,base+4,total-base)

def masked(meta,base,records):
    mask=bytearray(meta)
    patch(mask,base,112)
    for oid,slot,original,length,label in records:
        mask[slot+4:slot+12]=bytes(8)
    return sha256(mask).hexdigest()

def validate(old,new,label):
    if old==new:return
    if not label:
        require(shape(old)==shape(new) and header(new)[2]==5,'Keep original geometry and metadata')
        return
    try:
        fmt=text.Tables()
        before=fmt.parse(old,text.CFG);after=fmt.parse(new,text.CFG)
        edits={unit.key:unit.source for unit in after.units}
        require(fmt.render(before,edits,text.CFG)==new,'Changed text outside visible fields')
    except FormatError as e:raise GameAssetError('nameless','Invalid English table')from e

class V9:
    api_version=1
    version='1.0.0'
    codec_id='vn_nameless:v9'
    can_write=True
    def validate_config(self,config):names(config)
    def inspect(self,source,config):
        base,minimum,data,pin,records=names(config)
        total=size(source)
        require(minimum<=total<=MAX,'Unknown asset size')
        meta=read(source,0,data)
        check=bytearray(meta)
        patch(check,base,total)
        require(meta==check and masked(meta,base,records)==pin,'Unexpected v9 metadata')
        members=[];ranges=[]
        for oid,slot,original,length,label in records:
            rel,n=struct.unpack_from('<II',meta,slot+4)
            offset=rel+data
            require(12<=n<=CAP and offset+n<=total and
                    ((offset,n)==(original,length) or offset>=minimum and offset%8==0),
                    'Invalid asset bounds')
            ranges.append((offset,offset+n))
            path=f'tables/{oid}-{label}.asset' if label else f'textures/{oid}.texture'
            members.append(ArchiveMember(str(oid),path,n,(slot,offset,label)))
        ranges.sort()
        require(all(a[1]<=b[0] for a,b in zip(ranges,ranges[1:])),'Overlapping objects')
        return ArchiveIndex(self.codec_id,tuple(members),(total,sha256(meta).digest()))

    def checked(self,source,index,config):
        fresh=self.inspect(source,config)
        require(type(index)is ArchiveIndex and index==fresh and index.state==fresh.state
                and all(a.state==b.state for a,b in zip(index.members,fresh.members)),'Stale index')
        return fresh

    def read_member(self,source,index,key,output,config):
        index=self.checked(source,index,config)
        m=next((x for x in index.members if x.key==key),None)
        require(m is not None and output is not source and output.tell()==size(output)==0,'Invalid output or member')
        emit(output,read(source,m.state[1],m.size))

    def rebuild(self,source,index,replacements,output,config):
        index=self.checked(source,index,config)
        require(isinstance(replacements,Mapping) and set(replacements)<={x.key for x in index.members}
                and output is not source and output.tell()==size(output)==0,'Invalid output or replacement')
        base,minimum,data,pin,records=names(config)
        meta=bytearray(read(source,0,data))
        total=index.state[0];end=total;plans=[]
        for m in index.members:
            if m.key not in replacements:continue
            f=replacements[m.key]
            require(f is not source and f is not output,'Aliased streams')
            slot,offset,label=m.state
            old=read(source,offset,m.size)
            replacement=read(f,0,size(f))
            if old==replacement:continue
            validate(old,replacement,label)
            pos=(end+7)&~7
            end=pos+len(replacement)
            require(end<=MAX,'Export exceeds Unity v9 budget')
            struct.pack_into('<II',meta,slot+4,pos-data,len(replacement))
            plans.append((f,pos,len(replacement),sha256(replacement).digest()))
        patch(meta,base,end)
        emit(output,meta)
        for i in range(data,total,1048576):
            emit(output,read(source,i,min(total-i,1048576)))
        for f,pos,length,digest in plans:
            b=read(f,0,length)
            require(sha256(b).digest()==digest,'Replacement changed during write')
            emit(output,bytes(pos-output.tell()))
            emit(output,b)
        require(output.tell()==end,'Wrong exported length')
