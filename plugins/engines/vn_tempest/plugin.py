# SPDX-License-Identifier: GPL-3.0-only
"""Tempest exact Windows 6000.3.6f1. Static file access only."""
from plugins.vn_unity_container.snapshot import same
from collections import defaultdict, Counter
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import PurePosixPath
import json
import re
import struct
from zlib import crc32
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, Unit, FormatError, GameAssetError, NativePackageContext
from plugins.vn_unity_container import nosleep_complete as ns, texture, serialized
from plugins.vn_unity_container.archive import _write, _size, _aliases
from plugins.vn_unity_container.circus_storage import CONFIG, Patch
from plugins.vn_unity_container.mermaid_large import MermaidLargeBundle
from plugins.vn_unity_container.bundle_textures import RangeReader, NodeStream
from plugins.vn_unity_container.pack_catalog_hash import fingerprint
from plugins.vn_unity_container.nosleep_catalog import Catalog as CatalogueBase
from plugins.vn_unity_container.crunch_image import NativeCrunchImage, VARIANT as CRUNCH
from plugins.vn_unity_container import native_crunch
from plugins.vn_unity_container.circus_storage import HEADER, STORAGE, NODE, pack, BLOCK
from plugins.vn_unity_container.projection import Projection
UNITY='6000.3.6f1'
ROOT='evenifTEMPEST_Data/'
AA=ROOT+'StreamingAssets/aa/'
CAT=AA+'catalog.bin'
HASH=AA+'catalog.hash'
SET=AA+'settings.json'
SER={'variant':serialized.VARIANT,'unity_version':UNITY}
CFG={'variant':'tempest-6000-3-6-native-v1'}
NS='vn_tempest:'
MiB=1024**2

def need(ok):
    if not ok:
        raise GameAssetError('layout','Unexpected Tempest native data, bounds or edit')

def read(src,at,n):
    need(0<=n<=256*MiB and 0<=at<=_size(src)-n)
    src.seek(at)
    raw=b''.join(src.read(min(n-i,65536)) for i in range(0,n,65536))
    need(len(raw)==n)
    return raw

def emit(stream,data):
    for i in range(0,len(data),65536):
        _write(stream,data[i:i+65536])

class Layout:
    unity_version=UNITY

    @staticmethod
    def describe_texture(prefix,version,size):
        need(version==UNITY)
        # 6000.0 field layout validated against every serialized texture.
        item=texture.describe(prefix,'6000.0.59f2',size,allow_blocks=True,allow_bc7=True,allow_streaming_mipmaps=True)
        return replace(item,unity_version=UNITY)

class Raw(Layout,ns.NoSleepAllRaw):
    codec_id=NS+'raw'
    variant='tempest-raw-v1'

class Bc1(Layout,ns.NoSleepAllBc1):
    codec_id=NS+'bc1'
    variant='tempest-bc1-v1'

class Bc3(Layout,ns.NoSleepAllBc3):
    codec_id=NS+'bc3'
    variant='tempest-bc3-v1'

class Bc7(Layout,ns.NoSleepAllBc7):
    codec_id=NS+'bc7'
    variant='tempest-bc7-v1'

IMAGES=(Raw,Bc1,Bc3)

class Storage(MermaidLargeBundle):
    storage_read_limit=4*MiB

    def inspect(self,src,config=CONFIG):
        index=self._inspect(src,config,private_node_limit=4*1024*MiB)
        s=index.state
        player,i=self._string(src,12)
        engine,_=self._string(src,i)
        need((s.format,s.flags,player,engine)==(8,579,b'5.x.x',UNITY.encode()))
        need(not any(s.metadata[:16]+s.header_padding+s.data_padding) and s.expanded<=1200*MiB)
        need(all(b.flags in (0,3) and b.expanded<=self.storage_read_limit for b in s.blocks))
        return index

    def crc(self,src,index):
        value=0
        for b in index.state.blocks:
            value=crc32(self.block(src,b),value)
        return value

def u(x,i):
    need(0<=i<=len(x)-4)
    return struct.unpack_from('<I',x,i)[0]

def st(x,i):
    size=u(x,i)
    j=i+4+size
    k=(j+3)&~3
    need(k<=len(x) and not any(x[j:k]))
    return x[i+4:j].decode('utf8'),k

class Census(CatalogueBase):
 def __init__(self,x):
  self.raw=x;self.strings={};self.string_bytes=0
  magic,ver,self.keys,*_=self.values(0,'8I')
  need((magic,ver)==(0x0de38942,2) and len(x)==6273568)
 def items(self):
  locs=set()
  for a in self.vector(self.keys,8):
   g=self.values(a,'II')[1]
   locs.update(self.values(item,'I')[0] for item in self.vector(g,4))
  for at in locs:
   _,internal,provider,_,_,extra,_=self.values(at,'7I')
   if extra==0xffffffff:continue
   typ,payload=self.values(extra,'II')
   cls=self.values(typ,'II')[1]
   if self.text(cls,'.').endswith('AssetBundleRequestOptions'):
    path=self.text(internal,'/').replace('\\','/')
    _,_,crc,size,common=self.values(payload,'5I')
    flags=self.values(common,'hBBi')[-1]
    yield path,crc,size,flags,payload

def options(x):
    catalog=Census(x)
    paths={}
    offsets=set()
    head='{UnityEngine.AddressableAssets.Addressables.RuntimePath}/StandaloneWindows64/'
    for path,crc,size,flags,off in catalog.items():
        need(path.startswith(head) and flags==4 and crc and off not in offsets)
        offsets.add(off)
        paths[AA+'StandaloneWindows64/'+path[len(head):]]=(size,crc,off+8)
    need(len(paths)==12048)
    return paths


def identity(f):
    import os
    try:
        s=os.fstat(f.fileno())
        if s.st_ino:return (s.st_dev,s.st_ino)
    except (AttributeError,TypeError,OSError,ValueError):pass
    return (id(f),)

def imagefmt(cls):
    return {'variant':cls.variant,'unity_version':UNITY}

class Package:
    version='1.0.0'
    api_version=2
    batch_read_api_version=1
    can_write=True
    codec_id=NS+'native'

    def __init__(self,cancellation=None):
        self.b=Storage(cancellation)
        self.s=serialized.SerializedArchiveCodec(cancellation)

    def validate_config(self,config):
        need(isinstance(config,Mapping) and dict(config)==CFG)

    def validate_context(self,config,*,context):
        self.validate_config(config)
        need(type(context) is NativePackageContext)

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        need(3<len(sources)<=3000 and {CAT,HASH,SET}<=set(sources))
        hashes=[]
        cat=read(sources[CAT],0,_size(sources[CAT]))
        need(fingerprint(cat)==read(sources[HASH],0,32))
        info=json.loads(read(sources[SET],0,_size(sources[SET])))
        loc,=info['m_CatalogLocations']
        need(info['m_AddressablesVersion']=='2.8.0' and not loc['m_Dependencies']
            and loc['m_InternalId']=='{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.bin')
        catalog=options(cat)
        members=[]
        for ordinal,(name,src) in enumerate(sorted(sources.items())):
            need(name.startswith(AA) and _size(src)<=256*MiB)
            digest=sha256()
            for chunk in self.s.blocks(src,0,_size(src)):digest.update(chunk)
            hashes.append((name,digest.digest()))
            if name in (CAT,HASH,SET):continue
            need(name in catalog and catalog[name][0]==_size(src))
            outer=self.b.inspect(src)
            reader=RangeReader(src,self.b,outer)
            nodes={node.name.decode():node for node in outer.state.nodes}
            ranges=[]
            for j,node in enumerate(outer.state.nodes):
                if node.flags!=4:continue
                stream=NodeStream(reader,node)
                index=self.s.inspect(stream,SER)
                for m in index.members:
                    r=m.state
                    if r.class_id!=28:continue
                    start=index.state.data_offset+r.relative_offset
                    x=read(stream,start,min(2048,r.size))
                    _,p=st(x,0)
                    if u(x,p+4)==u(x,p+8)==0:continue
                    lay=Layout.describe_texture(x,UNITY,r.size)
                    header=lay.prefix[:-4]+struct.pack('<I',lay.byte_count)
                    fam={10:'bc1',12:'bc3'}.get(lay.native_format,'raw')
                    if lay.stream_path:
                        resource=nodes[lay.stream_path.rsplit('/',1)[-1]]
                        need(resource.flags==0 and lay.stream_offset+lay.byte_count<=resource.size)
                        addr=resource.offset+lay.stream_offset
                    else:addr=node.offset+start+lay.pixel_offset
                    key=f'f{ordinal:04d}-s{j:02d}-o{r.ordinal:06d}'
                    ranges.append((addr,addr+lay.byte_count))
                    members.append(ArchiveMember(key,f'{fam}/{key}.texture2d',
                        len(header)+lay.byte_count,('img',name,addr,header,lay.native_format)))
            ranges.sort()
            need(all(a[1]<=b[0] for a,b in zip(ranges,ranges[1:])))
        return ArchiveIndex(self.codec_id,tuple(members),tuple(hashes))

    def capture(self,sources,index,config,context):
        fresh=self.inspect(sources,config,context=context)
        need(type(index) is ArchiveIndex and fresh==index and fresh.state==index.state
             and all(a.state==b.state for a,b in zip(index.members,fresh.members,strict=True)))
        return fresh

    def read_member(self,sources,index,key,output,config,*,context):
        @contextmanager
        def opened(_):
            yield output
        self.read_members(sources,index,(key,),opened,config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        fresh=self.capture(sources,index,config,context)
        need(type(keys) is tuple and len(keys)==len(set(keys)))
        active=None
        inputs={identity(f) for f in sources.values()}
        for key in keys:
            m=fresh.member(key)
            kind,file,at,header,special=m.state
            if active!=file:
                src=sources[file]
                outer=self.b.inspect(src)
                reader=RangeReader(src,self.b,outer)
                active=file
            with open_output(key) as out:
                need(identity(out) not in inputs)
                emit(out,header)
                n=m.size-len(header)
                for i in range(0,n,32768):
                    size=min(n-i,32768)
                    _write(out,reader.read(at+i,size))

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh=self.capture(sources,index,config,context)
        need(set(outputs)==set(sources))
        busy={identity(f) for f in (*sources.values(),*replacements.values())}
        for out in outputs.values():
            key=identity(out)
            need(key not in busy)
            busy.add(key)
        byfile=defaultdict(list)
        for key,body in replacements.items():
            m=fresh.member(key)
            _,file,at,header,special=m.state
            need(_size(body)==m.size and read(body,0,len(header))==header)
            byfile[file].append(Patch(at,at+m.size-len(header),body,len(header)))
        catalog=read(sources[CAT],0,_size(sources[CAT]))
        wire=options(catalog)
        cat=bytearray(catalog)
        for file,src in sources.items():
            if file in (CAT,HASH):continue
            if file not in byfile:
                for chunk in self.s.blocks(src,0,_size(src)):_write(outputs[file],chunk)
                continue
            outer=self.b.inspect(src)
            need(self.b.crc(src,outer)==wire[file][1])
            result=BytesIO()
            self.b.rebuild_blocks(src,outer.state,sorted(byfile[file],key=lambda p:p.start),result)
            check=self.b.inspect(result)
            need(outer.state.nodes==check.state.nodes)
            struct.pack_into('<II',cat,wire[file][2],self.b.crc(result,check),_size(result))
            emit(outputs[file],result.getvalue())
        emit(outputs[CAT],bytes(cat))
        emit(outputs[HASH],fingerprint(bytes(cat)))

if __package__:
    from .labels import PLAN
else:
    from labels import PLAN
MET=ROOT+'il2cpp_data/Metadata/global-metadata.dat'
def dump(items):
    return json.dumps(items,ensure_ascii=False,separators=(',',':')).encode('utf8')

TOKENS=re.compile(r'%[A-Z_]+%|\[[^\]\n]+\]|<[^<>\n]+>|\{[^{}]*\}|\\[nrt]|[\r\n{}<>]')
class Text:
    version='1.0.0'
    api_version=1
    format_id=NS+'japanese'

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CFG:
            raise FormatError('config','Select exact Tempest Japanese text')

    def parse(self,raw,config):
        self.validate_config(config)
        try:
            if type(raw) is not bytes or len(raw)>48*MiB:raise ValueError
            rows=json.loads(raw)
            if not isinstance(rows,list) or not 1<=len(rows)<=50000:raise ValueError
            units=[]
            for i,(tag,speaker,text) in enumerate(rows):
                if not (isinstance(tag,str) and tag.isascii() and isinstance(text,str) and text.strip()
                        and (speaker is None or isinstance(speaker,str))):raise ValueError
                units.append(Unit(f'{tag}-{i:06d}',text,speaker=speaker,order=i))
        except (ValueError,TypeError,RecursionError) as error:
            raise FormatError('layout','Malformed projected text') from error
        return Document(self.format_id,raw,tuple(units),sha256(raw).digest())

    def render(self,document,translations,config):
        base=self.parse(document.raw,config)
        if base!=document or base.state!=document.state or not translations.keys()<={a.key for a in base.units}:
            raise FormatError('snapshot','Text identity changed')
        rows=json.loads(document.raw)
        for row,item in zip(rows,base.units,strict=True):
            text=translations.get(item.key,item.source)
            if text==item.source:continue
            if (not isinstance(text,str) or not text.strip() or '\0' in text or len(text.encode('utf8'))>65536
                    or TOKENS.findall(text)!=TOKENS.findall(item.source)):
                raise FormatError('control','Preserve control sequences and bounded nonempty text')
            row[2]=text
        return dump(rows)


def projected(rows,raw):
    if raw is None:return rows
    doc=Text().parse(dump(rows),CFG)
    edited=Text().parse(raw,CFG)
    need(len(doc.units)==len(edited.units))
    repl={a.key:b.source for a,b in zip(doc.units,edited.units,strict=True) if a.source!=b.source}
    need(Text().render(doc,repl,CFG)==raw)
    return json.loads(raw)



def meta_data(data):
    need(16840404<=len(data)<=32*MiB)
    magic,v,offset,size,n,at,amount,items=struct.unpack_from('<8I',data)
    need((magic,v,offset,size,n,items)==(0xfab11baf,39,380,326628,81657,81656))
    need((at==327008 and amount==4851231 and len(data)==16840404) or
         (at==16840404 and amount==len(data)-at))
    offsets=struct.unpack_from('<81657I',data,offset)
    need(offsets[0]==0 and offsets[-1]==amount)
    need(all(a<=b for a,b in zip(offsets,offsets[1:])))
    words=[data[at+a:at+b] for a,b in zip(offsets,offsets[1:])]
    rows=[]
    for position,role,lid in PLAN:
        speaker=(words[lid].decode() if lid else f'CMsg {role}') if role>0 else None
        rows.append(['named' if lid else ('role' if role>0 else 'narration'),speaker,words[position].decode()])
    return words,rows,dump(rows)

class Literals:
    codec_id=NS+'literals'
    version='1.0.0'
    api_version=1
    can_write=True

    def validate_config(self,config):
        need(isinstance(config,Mapping) and dict(config)==CFG)

    def inspect(self,src,config):
        self.validate_config(config)
        need(_size(src)<=32*MiB)
        x=read(src,0,_size(src))
        _,_,raw=meta_data(x)
        return ArchiveIndex(self.codec_id,(ArchiveMember('jp','jp/literals.txt',len(raw),sha256(raw).digest()),),sha256(x).digest())

    def read_member(self,src,index,key,output,config):
        need(not _aliases(src,output) and key=='jp' and same(self.inspect(src,config),index))
        emit(output,meta_data(read(src,0,_size(src)))[2])

    def rebuild(self,src,index,replacements,output,config):
        need(not _aliases(src,output) and set(replacements)<={'jp'} and same(self.inspect(src,config),index))
        origin=read(src,0,_size(src))
        if not replacements:
            emit(output,origin)
            return
        body=replacements['jp']
        need(not _aliases(output,body))
        words,rows,before=meta_data(origin)
        edit=read(body,0,_size(body))
        if edit==before:
            emit(output,origin)
            return
        updated=projected(rows,edit)
        for (i,_,_),row in zip(PLAN,updated,strict=True):
            words[i]=row[2].encode()
        # Preserve every existing section at its original physical offset.
        # Only the literal offset vector and literal-data header are mutable.
        out=bytearray(origin[:16840404])
        addr=len(out)
        for i,word in enumerate(words):
            struct.pack_into('<I',out,380+i*4,len(out)-addr)
            out.extend(word)
        struct.pack_into('<I',out,380+len(words)*4,len(out)-addr)
        struct.pack_into('<II',out,20,addr,len(out)-addr)
        check=bytes(out)
        verify,_,raw=meta_data(check)
        need(verify==words and raw==edit and check[327008:addr]==origin[327008:addr])
        emit(output,check)


def setup(context):
    context.register_archive_codec(Literals())
    context.register_format(Text())
    context.register_package_codec(Package())
    for codec in IMAGES:context.register_image_codec(codec())
