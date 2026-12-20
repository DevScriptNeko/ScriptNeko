# SPDX-License-Identifier: GPL-3.0-only
"""Everlasting Flowers exact Windows 2022.3.7f1. Static file access only."""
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
from plugins.vn_unity_container.investigations_catalog import Catalog

UNITY='2022.3.7f1'
ROOT='everlastingflowers_Data/'
AA=ROOT+'StreamingAssets/aa/'
CAT=AA+'catalog.json'
SET=AA+'settings.json'
SER={'variant':serialized.VARIANT,'unity_version':UNITY}
CFG={'variant':'everlasting-2022-7-native-v1'}
NS='vn_everlasting_flowers:'
MiB=1024**2

def need(ok):
    if not ok:
        raise GameAssetError('layout','Unexpected Everlasting Flowers native data, bounds or edit')

def read(src,at,n):
    need(0<=n<=320*MiB and 0<=at<=_size(src)-n)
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
        item=texture.describe(prefix,UNITY,size,allow_blocks=True,allow_bc7=True,allow_streaming_mipmaps=True)
        return replace(item,unity_version=UNITY)

class Raw(Layout,ns.NoSleepAllRaw):
    codec_id=NS+'raw'
    variant='everlasting-raw-v1'

class Bc1(Layout,ns.NoSleepAllBc1):
    codec_id=NS+'bc1'
    variant='everlasting-bc1-v1'

class Bc3(Layout,ns.NoSleepAllBc3):
    codec_id=NS+'bc3'
    variant='everlasting-bc3-v1'

class Bc7(Layout,ns.NoSleepAllBc7):
    codec_id=NS+'bc7'
    variant='everlasting-bc7-v1'

IMAGES=(Raw,Bc1,Bc3,Bc7)

class Storage(MermaidLargeBundle):
    storage_read_limit=4*MiB

    def inspect(self,src,config=CONFIG):
        index=self._inspect(src,config,private_node_limit=4*1024*MiB)
        s=index.state
        player,i=self._string(src,12)
        engine,_=self._string(src,i)
        need((s.format,s.flags,player,engine)==(8,579,b'5.x.x',UNITY.encode()))
        need(not any(s.metadata[:16]+s.header_padding+s.data_padding) and s.expanded<=4*1024*MiB)
        need(all(b.flags in (0,3,64) for b in s.blocks))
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

def encode(s):
    v=s.encode('utf8')
    return struct.pack('<I',len(v))+v+bytes(-len(v)%4)

def dump(items):
    return json.dumps(items,ensure_ascii=False,separators=(',',':')).encode('utf8')

TOKENS=re.compile(r'<[^<>\n]+>|\{[^{}]*\}|\\[nrt]|[\r\n{}<>]')
class Text:
    version='1.0.0'
    api_version=1
    format_id=NS+'english'

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CFG:
            raise FormatError('config','Select exact Everlasting Flowers English text')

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

def text_nodes(cab,index,edit=None,labels=None):
    rows=[]
    slots=[]
    blocks={}
    chapters=set()
    for member in index.members:
        r=member.state
        if r.class_id!=114:continue
        start=index.state.data_offset+r.relative_offset
        x=cab[start:start+r.size]
        title,i=st(x,28)
        if title!='localize' and not re.fullmatch('efEP0[1-6]_localize',title):continue
        need(title not in chapters)
        chapters.add(title)
        ui=title=='localize'
        ref=['id','scene','jaText','enText','zhCnText','zhTwText'] if ui else ['id','jaName','jaText','enName','enText','zhTwName','zhTwText','zhCnName','zhCnText']
        repeat,i=st(x,i)
        need(repeat==title and u(x,i)==0 and u(x,i+4)==len(ref))
        i+=8
        for expected in ref:
            field,i=st(x,i)
            need(field==expected)
        count=u(x,i)
        need(0<count<=1500)
        i+=4
        blocks[member.key]=x
        for z in range(count):
            key,i=st(x,i)
            if ui: scene,i=st(x,i)
            else:
                need(u(x,i)==0)
                i+=4
            for lang in range(4):
                a=i
                name,i=st(x,i)
                b=i
                text,i=st(x,i)
                # Never derive unit identity from an editable English display name.
                # All 3,026 named rows have the same JA/EN presence in this edition.
                if lang==0:source_actor=name.strip() or None
                if lang!=1:continue
                need(bool(name.strip())==bool(source_actor))
                if name.strip():
                    slots.append((member.key,a,b))
                    rows.append(['name',None,name])
                if text.strip():
                    slots.append((member.key,b,i))
                    rows.append(['ui' if ui else 'dialogue',source_actor,text])
        need(i==len(x))
    if not rows:
        need(edit is None)
        return b'',{}
    need(len(chapters)==7)
    result=projected(rows,edit)
    patches=defaultdict(list)
    for (key,a,b),row,want in zip(slots,rows,result,strict=True):
        if row[2]!=want[2]:
            patches[key].append((a,b,encode(want[2])))
    changed={}
    for key,edits in patches.items():
        data=blocks[key]
        buf=bytearray()
        pos=0
        for a,b,raw in edits:
            need(pos<=a<b<=len(data))
            buf.extend(data[pos:a])
            buf.extend(raw)
            pos=b
        buf.extend(data[pos:])
        changed[key]=bytes(buf)
    return dump(rows),changed


def append_objects(cab,index,changes):
    if not changes:return cab
    result=bytearray(cab)
    need(index.state.format==22)
    for k,data in changes.items():
        r=index.member(k).state
        need(r.class_id in (114,49))
        result.extend(bytes(-len(result)%8))
        struct.pack_into('<Q',result,r.offset_field,len(result)-index.state.data_offset)
        struct.pack_into('<I',result,r.size_field,len(data))
        result.extend(data)
    struct.pack_into('>Q',result,24,len(result))
    out=bytes(result)
    check=serialized.SerializedArchiveCodec().inspect(BytesIO(out),SER)
    need(len(check.members)==len(index.members))
    for k,data in changes.items():
        r=check.member(k).state
        i=check.state.data_offset+r.relative_offset
        need(out[i:i+r.size]==data)
    return out


class Package:
    api_version=2
    version='1.0.0'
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
        need(3<len(sources)<=80 and {CAT,SET}<=set(sources))
        hashes=[]
        for name,f in sorted(sources.items()):
            need(name.startswith(ROOT) and _size(f)<=768*MiB)
            digest=sha256()
            for chunk in self.s.blocks(f,0,_size(f)):digest.update(chunk)
            hashes.append((name,digest.digest()))
        cat=read(sources[CAT],0,_size(sources[CAT]))
        info=json.loads(read(sources[SET],0,_size(sources[SET])))
        loc,=info['m_CatalogLocations']
        need(info['m_AddressablesVersion']=='1.21.12' and not loc['m_Dependencies']
            and loc['m_InternalId']=='{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.json')
        catalog=Catalog(cat)
        labels=None
        members=[]
        for ordinal,(name,_) in enumerate(hashes):
            src=sources[name]
            if name.endswith('.bundle'):
                outer=self.b.inspect(src)
                need(name.startswith(AA+'StandaloneWindows64/'))
                key=PurePosixPath(name).name
                target=catalog.targets([key])[key]
                need(target.size==_size(src) and not target.crc)
                reader=RangeReader(src,self.b,outer)
                nodes={node.name.decode():node for node in outer.state.nodes}
                cabs=[(i,x.offset,read(NodeStream(reader,x),0,x.size)) for i,x in enumerate(outer.state.nodes) if x.flags==4]
            elif name.endswith('.assets'):
                cabs=[(0,0,read(src,0,_size(src)))]
                nodes=None
            else:
                need(name in (CAT,SET) or name.endswith('.resS'))
                continue
            for j,offset,cab in cabs:
                parser=self.s
                state=parser.inspect(BytesIO(cab),SER)
                pre=f'f{ordinal:02d}-s{j:02d}'
                raw,_=text_nodes(cab,state,labels=labels) if name.endswith('1bbf0837d99369d8eff7d924f05d5137.bundle') else (b'',{})
                if raw:
                    members.append(ArchiveMember(pre+'-text','english/'+pre+'.txt',len(raw),
                        ('txt',name,j,sha256(raw).digest())))
                for m in state.members:
                    r=m.state
                    if r.class_id!=28:continue
                    start=state.state.data_offset+r.relative_offset
                    x=cab[start:start+r.size]
                    _,pos=st(x,0)
                    if u(x,pos+8)==0 and u(x,pos+12)==0:continue
                    lay=Layout.describe_texture(x[:73728],UNITY,len(x))
                    prefix=lay.prefix[:-4]+struct.pack('<I',lay.byte_count)
                    file=name
                    if not lay.stream_path:
                        address=offset+start+lay.pixel_offset
                    elif nodes is None:
                        file=name+'.resS'
                        need(lay.stream_path==PurePosixPath(file).name and file in sources)
                        address=lay.stream_offset
                        need(address+lay.byte_count<=_size(sources[file]))
                    else:
                        stream=nodes[lay.stream_path.rsplit('/',1)[-1]]
                        need(stream.flags==0 and lay.stream_offset+lay.byte_count<=stream.size)
                        address=stream.offset+lay.stream_offset
                    family={10:'bc1',12:'bc3',25:'bc7'}.get(lay.native_format,'raw')
                    key=pre+f'-o{r.ordinal:06d}'
                    members.append(ArchiveMember(key,f'{family}/{key}.texture2d',len(prefix)+lay.byte_count,
                            ('img',file,address,prefix)))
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

    def get_text(self,src,index,j,labels,edits=None):
        if index:
            node=index.state.nodes[j]
            stream=NodeStream(RangeReader(src,self.b,index),node)
        else:stream=src
        cab=read(stream,0,_size(stream))
        snap=self.s.inspect(BytesIO(cab),SER)
        raw,changes=text_nodes(cab,snap,edits,labels)
        return raw,append_objects(cab,snap,changes)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        fresh=self.capture(sources,index,config,context)
        need(type(keys) is tuple and len(keys)==len(set(keys)))
        labels=None
        active=None
        for key in keys:
            m=fresh.member(key)
            kind,file,at,header=m.state
            if active!=file:
                src=sources[file]
                outer=self.b.inspect(src) if file.endswith('.bundle') else None
                if outer:reader=RangeReader(src,self.b,outer)
                active=file
            with open_output(key) as out:
                need(not any(_aliases(out,f) for f in sources.values()))
                if kind=='txt':
                    raw,_=self.get_text(src,outer,at,labels)
                    need(sha256(raw).digest()==header)
                    emit(out,raw)
                else:
                    emit(out,header)
                    n=m.size-len(header)
                    for i in range(0,n,65536):
                        size=min(n-i,65536)
                        _write(out,reader.read(at+i,size) if outer else read(src,at+i,size))

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh=self.capture(sources,index,config,context)
        need(set(outputs)==set(sources))
        for i,out in enumerate(outputs.values()):
            need(not any(_aliases(out,f) for f in (*sources.values(),*replacements.values(),*tuple(outputs.values())[:i])))
        byfile=defaultdict(list)
        for key,body in replacements.items():
            m=fresh.member(key)
            byfile[m.state[1]].append((m,body))
        catalog=read(sources[CAT],0,_size(sources[CAT]))
        wire=Catalog(catalog)
        labels=None
        adjust={}
        for file,src in sources.items():
            if file==CAT:continue
            if file not in byfile:
                for chunk in self.s.blocks(src,0,_size(src)):_write(outputs[file],chunk)
                continue
            outer=self.b.inspect(src) if file.endswith('.bundle') else None
            patches=[]
            edits={}
            for m,body in byfile[file]:
                kind,_,at,header=m.state
                if kind=='txt':
                    edits[at]=read(body,0,_size(body))
                else:
                    need(_size(body)==m.size and read(body,0,len(header))==header)
                    patches.append(Patch(at,at+m.size-len(header),body,len(header)))
            patches.sort(key=lambda p:p.start)
            if outer:
                result=BytesIO()
                if len(outer.state.blocks)==1 and outer.state.blocks[0].flags==64:
                    block,=outer.state.blocks
                    raw=bytearray(read(src,0,_size(src)))
                    end=0
                    for p in patches:
                        need(end<=p.start<p.end<=block.expanded)
                        raw[block.physical+p.start:block.physical+p.end]=read(p.stream,p.offset,p.end-p.start)
                        end=p.end
                    result=BytesIO(raw)
                else:self.b.rebuild_blocks(src,outer.state,patches,result)
                if edits:
                    mid=self.b.inspect(result)
                    updated={}
                    for j,edit in edits.items():
                        _,cab=self.get_text(result,mid,j,labels,edit)
                        updated[mid.members[j].key]=BytesIO(cab)
                    before=result
                    result=BytesIO()
                    self.b.rebuild(before,mid,updated,result,CONFIG)
                adjust[PurePosixPath(file).name]=(0,_size(result))
                emit(outputs[file],result.getvalue())
            else:
                original=bytearray(read(src,0,_size(src)))
                end=0
                for p in patches:
                    need(end<=p.start<p.end<=len(original))
                    original[p.start:p.end]=read(p.stream,p.offset,p.end-p.start)
                    end=p.end
                if edits:
                    _,original=self.get_text(BytesIO(original),None,0,labels,edits[0])
                emit(outputs[file],bytes(original))
        emit(outputs[CAT],wire.update(adjust) if adjust else catalog)


def setup(context):
    context.register_package_codec(Package())
    context.register_format(Text())
    for codec in IMAGES:
        context.register_image_codec(codec())
