# SPDX-License-Identifier: GPL-3.0-only
"""Exact 2021.3.18f1c1 carriers. Retain all 24 trailing bytes and native stream descriptors."""
import struct
from hashlib import sha256
from io import BytesIO
from dataclasses import dataclass
from contextlib import contextmanager
from scriptneko.sdk import ArchiveIndex,ArchiveMember,GameAssetError,NativePackageContext
from plugins.vn_unity_container.serialized import SerializedArchiveCodec,VARIANT
from plugins.vn_unity_container.exact_textures import level_size
from plugins.vn_unity_container.archive import _aliases,_size,_write
from plugins.vn_unity_container import native_crunch
from plugins.vn_unity_container.freeze import configuration,mapping
from .ui import NAMES,UI
from .dialogue import English, U32, separate, CAP

ROOT='The Hungry Lamb_Data/'
ASSETS=('globalgamemanagers.assets','resources.assets','sharedassets0.assets')
VERSION='2021.3.18f1c1'
CFG={'variant':VARIANT,'unity_version':VERSION}
EXPECTED=dict(zip(ASSETS,((1,0),(856,4),(159,22))))
ID='vn_hungry_lamb:unity-en'
LIMIT=2*1024**3

def require(test):
    if not test:
        raise GameAssetError('variant','Unexpected Hungry Lamb asset, descriptor, stream or replacement')

@dataclass(frozen=True)
class Record:
    start:int
    count:int
    fmt:int
    size:int
    head:bytes
    tail:bytes
    streamed:bool
    data_at:int
    geometry:tuple

def tex(raw,filename,side_size):
    require(128<=len(raw)<=80*1024**2)
    base=(U32.unpack_from(raw)[0]+7)&~3
    pos=base+88
    require(base<=4096 and pos+40<=len(raw) and raw[-24:]==bytes(24))
    w,h,size,stripped,fmt,levels=struct.unpack_from('<6I',raw,base+8)
    inline=U32.unpack_from(raw,pos-4)[0]
    if not size:
        require(not inline and not w and not h and raw[pos:]==bytes(40))
        return
    require(not stripped and struct.unpack_from('<II',raw,base+40)==(1,2))
    require(fmt in (1,3,4,10,12,28) and 1<=w<=8192 and 1<=h<=8192 and 1<=levels<=max(w,h).bit_length())
    require(size<=64*1024**2 and not U32.unpack_from(raw,pos-8)[0])
    if fmt!=28:
        require(size==sum(level_size(max(1,w>>i),max(1,h>>i),fmt) for i in range(levels)))
    if inline:
        require(size==inline and len(raw)==pos+size+40 and raw[-40:]==bytes(40))
        start=pos
    else:
        start,count,n=struct.unpack_from('<QII',raw,pos)
        path=(filename+'.resS').encode('ascii')
        require(count==size and n==len(path) and raw[pos+16:]==path+bytes((-n)%4+24) and start+size<=side_size)
    # Normalize only the temporary editor image. These headers are never
    # written to the game. Exact BC codecs share an internal legacy envelope.
    if fmt==28:
        require(not inline)
        prefix=suffix=b''
    elif fmt in (10,12):
        prefix=bytes(4)+struct.pack('<iiiii',w,h,size,fmt,levels)+bytes(4)+struct.pack('<ii',1,2)+bytes(24)+U32.pack(size)
        suffix=bytes(12)
    else:
        prefix=raw[:pos-4]+U32.pack(size)
        suffix=b''
    return Record(start,size,fmt,len(raw),prefix,suffix,not inline,pos,(w,h,levels))

class Package:
    codec_id=ID
    version='1.0.0'
    api_version=2
    batch_read_api_version=1
    can_write=True
    def __init__(self):
        self.ser=SerializedArchiveCodec()

    def validate_config(self,config):
        try:
            cfg=dict(configuration(config))
        except ValueError as exc:
            raise GameAssetError('config','Select an exact Hungry Lamb file') from exc
        require(set(cfg)=={'asset'} and cfg['asset'] in ASSETS)

    def validate_context(self,config,*,context):
        self.validate_config(config)
        require(type(context) is NativePackageContext and context.source_locale=='en')

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        filename=config['asset']
        path=ROOT+filename
        resource=path+'.resS'
        require(set(sources)=={path,resource})
        src,side=sources[path],sources[resource]
        length=_size(side)
        require(0<length<=LIMIT and 0<_size(src)<=1024**3 and not _aliases(src,side))
        inner=self.ser.inspect(src,CFG)
        members=[]
        empty=0
        # The append-only writer preserves the pinned original chapter bytes.
        # Keep source speaker labels stable when their localized display cells change.
        chapter=b''
        if filename==ASSETS[2]:
            chapter=self.ser.read(src,328241960,184480)
            require(sha256(chapter).hexdigest()=='9fa0496e4c82539e77893e356484881551a7032046af4eb9f80d76ae8cfcf9fb')
        text=[]
        for item in inner.members:
            n=item.state.path_id
            offset=inner.state.data_offset+item.state.relative_offset
            if item.state.class_id==28:
                require(item.size<=80*1024**2)
                raw=self.ser.read(src,offset,item.size)
                r=tex(raw,filename,length)
                if r is None:
                    empty+=1
                    continue
                members.append(ArchiveMember(item.key,f"fmt-{r.fmt}/"+item.name,len(r.head)+r.count+len(r.tail),r))
            elif (filename==ASSETS[2] and n in (224,225,226,228)) or (filename==ASSETS[1] and n==889):
                require(item.state.class_id==49 and item.size<=1024**2)
                members.append(ArchiveMember(item.key,'ui/'+NAMES[n]+'.textasset',item.size,NAMES[n]))
            elif filename==ASSETS[2] and n in (1277,1282):
                require(item.state.class_id==114 and 64<=item.size<=CAP)
                text.append(item)
                if n==1277:
                    require(item.size<=1024**2)
                    require(bool(chapter))
        require((sum(type(m.state) is not str for m in members),empty)==EXPECTED[filename])
        require(sum(type(m.state) is str for m in members)==(0,1,4)[ASSETS.index(filename)])
        require(len(text)==(2 if filename==ASSETS[2] else 0))
        for item in text:
            label='chapter' if item.state.path_id==1277 else 'book'
            count=item.size+(4+len(chapter) if label=='book' else 0)
            members.append(ArchiveMember(item.key,'english/'+label+'.object',count,label))
        hashed=sha256()
        for data in self.ser.blocks(side,0,length):
            hashed.update(data)
        return ArchiveIndex(ID,tuple(members),(inner,chapter,hashed.hexdigest()))

    def checked(self,sources,index,config,context):
        fresh=self.inspect(sources,config,context=context)
        require(type(index) is ArchiveIndex and fresh==index and fresh.state==index.state)
        return fresh

    def project(self,sources,index,item,config):
        path=ROOT+config['asset']
        src=sources[path]
        inner,chapter,_=index.state
        obj=inner.member(item.key)
        loc=inner.state.data_offset+obj.state.relative_offset
        r=item.state
        if type(r) is str:
            prefix=U32.pack(len(chapter))+chapter if r=='book' else b''
            return prefix+self.ser.read(src,loc,obj.size)
        pixels=(self.ser.read(sources[path+'.resS'],r.start,r.count) if r.streamed
                else self.ser.read(src,loc+r.start,r.count))
        if r.fmt==28:
            info=native_crunch.inspect(pixels)
            require((info.width,info.height,info.levels)==r.geometry and info.native_format==28)
        return r.head+pixels+r.tail

    def read_members(self,sources,index,keys,open_output,config,*,context):
        fresh=self.checked(sources,index,config,context)
        require(type(keys) is tuple and len(keys)<=len(fresh.members) and len(set(keys))==len(keys))
        for key in keys:
            item=fresh.member(key)
            raw=self.project(sources,fresh,item,config)
            require(len(raw)==item.size)
            with open_output(key) as target:
                for pos in range(0,len(raw),65536):
                    _write(target,raw[pos:pos+65536])

    def read_member(self,sources,index,key,output,config,*,context):
        @contextmanager
        def single(_):
            yield output
        self.read_members(sources,index,(key,),single,config,context=context)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh=self.checked(sources,index,config,context)
        path=ROOT+config['asset']
        side=path+'.resS'
        inner,chapter,_=fresh.state
        require(set(outputs)==set(sources) and all(_size(s)==0 for s in outputs.values()))
        try:
            changes=mapping(replacements,len(fresh.members))
        except ValueError as exc:
            raise GameAssetError('mapping','Invalid Hungry Lamb edit set') from exc
        streams=[*sources.values(),*changes.values(),*outputs.values()]
        require(not any(_aliases(a,b) for i,a in enumerate(streams) for b in streams[i+1:]))
        objects={}
        parts=[]
        end=_size(sources[side])
        total=0
        check_table=chapter
        check_book=None
        for key,stream in changes.items():
            item=fresh.member(key)
            original=self.project(sources,fresh,item,config)
            n=_size(stream)
            total+=n
            require(0<n<=80*1024**2 and total<=256*1024**2)
            candidate=self.ser.read(stream,0,n)
            require(_size(stream)==n and candidate==self.ser.read(stream,0,n))
            if candidate==original:
                continue
            r=item.state
            if type(r) is str:
                fmt=UI() if r in NAMES.values() else English()
                cfg={'table':r} if r in NAMES.values() else {'member':r}
                a=fmt.parse(original,cfg)
                b=fmt.parse(candidate,cfg)
                require([u.key for u in a.units]==[u.key for u in b.units])
                require(fmt.render(a,{u.key:u.source for u in b.units},cfg)==candidate)
                if r=='chapter':
                    check_table=candidate
                elif r=='book':
                    _,candidate=separate(candidate)
                    check_book=candidate
                objects[key]=BytesIO(candidate)
                continue
            obj=inner.member(key)
            loc=inner.state.data_offset+obj.state.relative_offset
            raw=bytearray(self.ser.read(sources[path],loc,obj.size))
            if r.fmt==28:
                old=native_crunch.inspect(original)
                new,_=native_crunch.unpack(candidate)
                require(old==new)
                data=candidate
                U32.pack_into(raw,r.data_at-72,len(data))
            else:
                require(len(candidate)==item.size and candidate.startswith(r.head) and candidate.endswith(r.tail))
                data=candidate[len(r.head):len(candidate)-len(r.tail)]
                require(len(data)==r.count)
            if r.streamed:
                pad=(-end)%16
                end+=pad
                struct.pack_into('<QI',raw,r.data_at,end,len(data))
                parts.append(bytes(pad)+data)
                end+=len(data)
                require(end<=LIMIT)
            else:
                raw[r.start:r.start+r.count]=data
            objects[key]=BytesIO(raw)
        if check_table!=chapter:
            if check_book is None:
                obj=next(i for i in inner.members if i.state.path_id==1282)
                check_book=self.ser.read(sources[path],inner.state.data_offset+obj.state.relative_offset,obj.size)
            English().parse(U32.pack(len(check_table))+check_table+check_book,{'member':'book'})
        self.ser.rebuild(sources[path],inner,objects,outputs[path],CFG)
        digest=sha256()
        for block in self.ser.blocks(sources[side],0,_size(sources[side])):
            digest.update(block)
            _write(outputs[side],block)
        require(digest.hexdigest()==fresh.state[2])
        for data in parts:
            for i in range(0,len(data),65536):
                _write(outputs[side],data[i:i+65536])
