# SPDX-License-Identifier: GPL-3.0-only
"""HyPack 0x300. Append selected edited members as native uncompressed records."""
import struct,binascii,os
from collections.abc import Mapping
from hashlib import sha256
from scriptneko.sdk import ArchiveMember,ArchiveIndex
from .cocotte import unpack,require

CFG={'variant':'local-hypack-300-cocotte'}
CHUNK=1024**2
LIMIT=16*1024**2
MAX=2**32-1
REFLECT=bytes(int(f'{v:08b}'[::-1],2)for v in range(256))

def crc(data,state=65535):
    start=REFLECT[state&255]*256+REFLECT[state>>8]
    end=binascii.crc_hqx(data.translate(REFLECT),start)
    return REFLECT[end&255]*256+REFLECT[end>>8]

def length(f):
    pos=f.tell();f.seek(0,2);n=f.tell();f.seek(pos)
    return n

def read(f,offset,n):
    require(offset>=0 and 0<=n<=LIMIT,'Invalid bounded read')
    f.seek(offset)
    data=b''.join(f.read(min(n-i,CHUNK)) for i in range(0,n,CHUNK))
    require(len(data)==n,'Truncated HyPack archive')
    return data

def write(out,raw):
    for i in range(0,len(raw),CHUNK):
        piece=raw[i:i+CHUNK]
        require(out.write(piece)==len(piece),'Short output')

def distinct(f,g):
    require(f is not g,'Aliased streams')
    try:a,b=os.fstat(f.fileno()),os.fstat(g.fileno())
    except (OSError,AttributeError):return
    require(not a.st_ino or (a.st_dev,a.st_ino)!=(b.st_dev,b.st_ino),'Aliased files')

def name(raw):
    parts=[]
    for field in (raw[:21],raw[21:24]):
        body,sep,pad=field.partition(b'\0')
        require(not any(pad),'Unexpected name padding')
        try:parts.append(body.decode('cp932'))
        except UnicodeError:require(False,'Bad CP932 name')
    require(all(parts) and not any(c in '/\\:*?"<>|' for c in ''.join(parts)),'Invalid native path')
    return '.'.join(parts)

def expand(f,m):
    offset,n,method,checksum,ordinal=m.state
    raw=read(f,offset,n)
    require(crc(raw)==checksum,'Member CRC16 mismatch')
    return unpack(raw,m.size) if method==2 else raw

class Archive:
    batch_read_api_version=1
    def read_members(self,source,index,keys,open_output,config):
        fresh=self.checked(source,index,config)
        require(type(keys)is tuple and len(set(keys))==len(keys),'Duplicate member ID')
        for key in keys:
            with open_output(key) as output:
                write(output,expand(source,fresh.member(key)))
        self.checked(source,index,config)

    api_version=1
    codec_id='vn_hypack_local:archive'
    version='1.0.0'
    can_write=True
    def validate_config(self,config):
        require(isinstance(config,Mapping) and dict(config)==CFG,'Select HyPack 300 Cocotte')
    def directory(self,f,config):
        self.validate_config(config)
        size=length(f)
        require(66<=size<=MAX,'Unknown archive size')
        head=read(f,0,16)
        tag,start,count=struct.unpack('<8sII',head)
        start+=16
        require(tag==b'HyPack\x00\x03' and 1<=count<=5000 and not start%16
                and start+48*count+2==size,'Unsupported HyPack directory')
        directory=read(f,start,count*48)
        footer=read(f,size-2,2)
        names=set();members=[];ranges=[]
        for i in range(count):
            row=directory[48*i:48*i+48]
            path=name(row)
            require(path.casefold() not in names,'Duplicate name')
            names.add(path.casefold())
            offset,plain,stored,method,flag,checksum=struct.unpack_from('<IIIBBH',row,24)
            offset+=16
            require(method in (0,2) and flag==1 and (method==2 or stored==plain)
                    and not offset%16 and 0<plain<=LIMIT and 0<stored<=LIMIT and offset+stored<=start,
                    'Unexpected member or storage method')
            ranges.append((offset,offset+stored))
            # Leave unrelated files entirely outside the editable projection.
            if path.lower().endswith(('.bmp','.png','.kgo')) or path.lower() in ('song.txt','song.id'):
                members.append(ArchiveMember(f'entry-{i}',path,plain,(offset,stored,method,checksum,i)))
        ranges.sort()
        require(members and all(a[1]<=b[0]for a,b in zip(ranges,ranges[1:])),'Invalid member layout')
        return ArchiveIndex(self.codec_id,tuple(members),(size,head,directory,footer))

    def inspect(self,source,config):
        index=self.directory(source,config)
        size,head,directory,footer=index.state
        state=65535
        for pos in range(0,size-2,CHUNK):
            state=crc(read(source,pos,min(size-2-pos,CHUNK)),state)
        require(state==int.from_bytes(footer,'little'),'Archive CRC16 mismatch')
        return index

    def checked(self,f,index,config):
        fresh=self.directory(f,config)
        require(type(index)is ArchiveIndex and index==fresh and index.state==fresh.state
                and all(a.state==b.state for a,b in zip(index.members,fresh.members)),'Stale directory')
        return fresh

    def read_member(self,source,index,key,output,config):
        distinct(source,output)
        fresh=self.checked(source,index,config)
        require(length(output)==output.tell()==0,'Output must be empty')
        write(output,expand(source,fresh.member(key)))

    def rebuild(self,source,index,replacements,output,config):
        fresh=self.checked(source,index,config)
        distinct(source,output)
        require(isinstance(replacements,Mapping) and set(replacements)<={m.key for m in fresh.members}
                and output.tell()==length(output)==0,'Invalid outputs or replacement keys')
        size,header,rows,footer=fresh.state
        rows=bytearray(rows)
        plans=[];end=size
        for m in fresh.members:
            if m.key not in replacements:continue
            f=replacements[m.key]
            distinct(f,source);distinct(f,output)
            data=read(f,0,length(f))
            require(data,'Empty replacement')
            if data==expand(source,m):continue
            aligned=(end+15)&~15
            plans.append((aligned,f,len(data),sha256(data).digest()))
            end=aligned+len(data)
            require(end+len(rows)+18<=MAX,'Archive is too large')
            struct.pack_into('<IIIBBH',rows,48*m.state[-1]+24,aligned-16,len(data),len(data),0,1,crc(data))
        start=(end+15)&~15
        old_state=crc(header)
        new_header=header[:8]+struct.pack('<I',start-16)+header[12:] if plans else header
        write(output,new_header)
        state=crc(new_header)
        for pos in range(16,size-2,CHUNK):
            b=read(source,pos,min(CHUNK,size-2-pos))
            old_state=crc(b,old_state)
            if plans:state=crc(b,state)
            write(output,b)
        require(old_state==int.from_bytes(footer,'little'),'Source changed during copy')
        write(output,footer)
        if not plans:return
        state=crc(footer,state)
        for offset,f,n,pin in plans:
            body=read(f,0,n)
            require(sha256(body).digest()==pin,'Changed replacement stream')
            segment=bytes(offset-output.tell())+body
            state=crc(segment,state)
            write(output,segment)
        final=bytes(start-output.tell())+bytes(rows)
        write(output,final+struct.pack('<H',crc(final,state)))
