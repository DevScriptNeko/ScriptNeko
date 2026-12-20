# SPDX-License-Identifier: GPL-3.0-only
"""Exact YU-NO clear stored CPK layouts, with physical offsets separate from TOC order."""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from io import BytesIO
from . import zz, zz_native, atlas
from scriptneko.sdk import FormatError
from hashlib import sha256
import os
from scriptneko.sdk import ArchiveIndex, ArchiveMember, RasterImageCodec
from .utf import PACKET, MAX_ARCHIVE, MAX_MEMBER, aligned, table, write, read, size, fail

FORMAT='vn_yuno_clear:stored-cpk'
VARIANT='yuno-stored-cpk-7-14-v1'
ALT=b'=\x013\0'
STANDARD=b'SC3\0'
DISABLED=frozenset({0,2,6,85,170,171,405,406,407,408,409,410,411,412,610,682,878,879,881})
PINS={'bg': '69d0c3e698b717db719de9d01b22374d19e706554a3d3b076dda1a91a517c2c0', 'manual': 'ef2a9a1df59e4a1c542b5ee9cea486daa38c4ec4e2752a48d8cf55bfad4176b4', 'mask': '2ac647068d15b3eb78892cbff14beba6bd67ec593c75f9137d1683ba89e0508d', 'chara': 'e80fff36e5374a4161c556cb6941432b88aaa26880231aafebccfb205ff26959', 'script': '92f85c1c9805490dfcb461529346f33228fccb03de8e707a28877e81a3dd5602', 'system': 'c2644046eff9071f3c8213f1757d03567c49ce1004290d5f037a2f083b4bbe8f'}


def require(ok):
    if not ok:
        fail('variant','Expected a qualified clear YU-NO archive layout')


def packet(source,at,tag):
    kind,marker,n=PACKET.unpack(read(source,at,PACKET.size))
    require((kind,marker)==(tag,255) and 32<=n<=256*1024)
    raw=read(source,at+16,n)
    rows,_=table(raw,0,n)
    return rows,raw


def change(header,base,cell,value):
    off=base+16+cell.position
    require(cell.kind in (4,6))
    width=4 if cell.kind==4 else 8
    require(0<=value<1<<(width*8) and off+width<=len(header))
    header[off:off+width]=value.to_bytes(width,'big')


@dataclass(frozen=True)
class Item:
    start:int
    length:int
    tag:bytes
    kind:str


@dataclass(frozen=True)
class State:
    slot:str
    items:tuple
    length:int
    digest:str


def directory(source,slot):
    length=size(source)
    require(4096<length<=MAX_ARCHIVE)
    rows,_=packet(source,0,b'CPK ')
    require(len(rows)==1)
    head=rows[0]
    content=head['ContentOffset'].value
    end=head['EtocOffset'].value
    require(head['TocOffset'].value==2048 and content<=256*1024 and 4096<=content<=end<=length
            and length-end==head['EtocSize'].value<=128*1024 and head['ContentSize'].value==end-content)
    front=bytearray(read(source,0,content))
    tail=read(source,end,length-end)
    for k in ('ContentSize','EnabledDataSize','EnabledPackedSize','EtocOffset'):
        change(front,0,head[k],0)
    toc,raw=packet(source,2048,b'TOC ')
    strings=8+int.from_bytes(raw[12:16],'big')
    require(0<len(toc)==head['Files'].value<=1600)
    items=[]; total=0
    for i,r in enumerate(toc):
        a=strings+r['FileName'].value
        b=raw.find(b'\0',a)
        require(strings<=a<b<len(raw))
        ext=raw[a:b].lower().split(b'.')[-1]
        start=2048+r['FileOffset'].value
        amount=r['FileSize'].value
        require(4<=amount==r['ExtractSize'].value<=MAX_MEMBER and start>=content and start+amount<=end)
        for k in ('FileOffset','FileSize','ExtractSize'):
            change(front,2048,r[k],0)
        tag=read(source,start,4)
        kind='retain'
        if ext==b'png':
            require(tag==b'\x89PNG')
            kind='png'
        if ext==b'scx':
            require(tag in (STANDARD,ALT) and slot=='script')
            if i not in DISABLED:
                kind='sc3'
        items.append(Item(start,amount,tag,kind))
        total+=amount
    require(head['EnabledPackedSize'].value==head['EnabledDataSize'].value==total*2)
    cursor=content
    for item in sorted(items,key=lambda q:q.start):
        require(item.start==cursor)
        last=cursor+item.length
        cursor=aligned(last)
        require(cursor<=end and not any(read(source,last,cursor-last)))
    require(cursor==end)
    pin=sha256(bytes(front)+tail).hexdigest()
    return head,toc,front,tail,tuple(items),pin


def distinct(a,b):
    if a is b:return False
    try:return not os.path.samestat(os.fstat(a.fileno()),os.fstat(b.fileno()))
    except (OSError,AttributeError):return True


class Stored:
    codec_id=FORMAT
    api_version=1
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and set(config)=={'variant','slot'} and (config['variant']==VARIANT
                or (config['variant'] in (zz.VARIANT, zz_native.VARIANT) and config['slot']=='script'))
                and type(config['slot']) is str and config['slot'] in PINS)

    def inspect(self,source,config):
        self.validate_config(config)
        slot=config['slot']
        _,_,_,_,items,pin=directory(source,slot)
        require(PINS[slot]==pin)
        if config['variant'] in (zz.VARIANT, zz_native.VARIANT):
            item=items[zz.MEMBER]
            require(item.kind=='retain' and item.tag==STANDARD)
            payload=read(source,item.start,item.length)
            if config['variant']==zz.VARIANT:
                zz.native_index(payload)
            else:
                try:
                    zz_native.shadow(payload)
                except FormatError:
                    require(False)
            items=items[:zz.MEMBER]+(replace(item,kind='sc3'),)+items[zz.MEMBER+1:]
        members=tuple(ArchiveMember(str(i),f'{q.kind}/{i:04d}.{q.kind}',q.length,i) for i,q in enumerate(items))
        source.seek(0)
        digest=sha256()
        while data:=source.read(1024**2):
            digest.update(data)
        return ArchiveIndex(FORMAT,members,State(slot,items,size(source),digest.hexdigest()))

    def read_member(self,source,index,key,output,config):
        self.validate_config(config)
        require(type(index) is ArchiveIndex and index.codec_id==FORMAT and type(index.state) is State
                and index.state.slot==config['slot'] and size(source)==index.state.length and distinct(source,output))
        ordinal=index.member(key).state
        require(type(ordinal) is int and 0<=ordinal<len(index.state.items) and key==str(ordinal))
        item=index.state.items[ordinal]
        if ordinal==zz.MEMBER and index.state.slot=='script':
            require((item.kind=='sc3')==(config['variant'] in (zz.VARIANT, zz_native.VARIANT)))
            if item.kind=='sc3' and config['variant']==zz.VARIANT:
                write(output,zz.project(read(source,item.start,item.length)))
                return
        for offset in range(0,item.length,1024**2):
            raw=read(source,item.start+offset,min(1024**2,item.length-offset))
            if offset==0 and item.kind=='sc3' and item.tag==ALT:
                raw=STANDARD+raw[4:]
            write(output,raw)

    def rebuild(self,source,index,replacements,output,config):
        require(isinstance(replacements,Mapping) and distinct(source,output) and size(output)==0 and output.tell()==0)
        fresh=self.inspect(source,config)
        require(fresh.state==index.state and fresh.members==index.members)
        head,toc,front,tail,items,pin=directory(source,config['slot'])
        if config['variant'] in (zz.VARIANT, zz_native.VARIANT):
            items=items[:zz.MEMBER]+(replace(items[zz.MEMBER],kind='sc3'),)+items[zz.MEMBER+1:]
        require(pin==PINS[config['slot']] and items==fresh.state.items)
        edits={}
        for key,stream in replacements.items():
            i=fresh.member(key).state
            q=items[i]
            require(q.kind!='retain' and i not in edits and distinct(stream,source) and distinct(stream,output))
            n=size(stream)
            require(4<=n<=MAX_MEMBER and read(stream,0,4)==(STANDARD if q.kind=='sc3' else q.tag))
            if i==zz.MEMBER and config['variant'] in (zz.VARIANT, zz_native.VARIANT):
                before,after=read(source,q.start,q.length),read(stream,0,n)
                if config['variant']==zz.VARIANT:
                    stream=BytesIO(zz.restore(before,after))
                else:
                    try:
                        zz_native.validate_change(before,after)
                    except FormatError:
                        require(False)
            edits[i]=stream,n
        order=sorted(range(len(items)),key=lambda i:items[i].start)
        cursor=len(front);total=0
        for i in order:
            n=edits[i][1] if i in edits else items[i].length
            change(front,2048,toc[i]['FileOffset'],cursor-2048)
            change(front,2048,toc[i]['FileSize'],n)
            change(front,2048,toc[i]['ExtractSize'],n)
            cursor=aligned(cursor+n)
            total+=n
        require(cursor+len(tail)<=MAX_ARCHIVE)
        for name,value in [('ContentSize',cursor-len(front)),('EtocOffset',cursor),('EnabledDataSize',total*2),('EnabledPackedSize',total*2)]:
            change(front,0,head[name],value)
        write(output,bytes(front))
        for i in order:
            item=items[i]
            stream,n=edits.get(i,(source,item.length))
            pos=0 if i in edits else item.start
            write(output,item.tag)
            for x in range(4,n,1024**2):
                write(output,read(stream,pos+x,min(n-x,1024**2)))
            write(output,bytes(aligned(n)-n))
        write(output,tail)


def setup(context):
    context.register_format(zz_native.NativeZZ())
    context.register_format(atlas.Atlas())
    context.register_archive_codec(Stored())
    context.register_image_codec(RasterImageCodec('vn_yuno_clear:png'))
