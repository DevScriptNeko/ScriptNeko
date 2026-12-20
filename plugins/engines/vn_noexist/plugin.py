# SPDX-License-Identifier: GPL-3.0-only
"""The NOexistenceN of you AND me, Windows 2022.3.62f2c1. Static file access only."""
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
from plugins.vn_unity_container.catalog_hash import fingerprint
from plugins.vn_unity_container.nosleep_catalog import Catalog
from plugins.vn_unity_container.snapshot import same

UNITY='2022.3.62f2c1'
ROOT='TheNOexistenceNofyouANDme_Data/'
SER={'variant':serialized.VARIANT,'unity_version':UNITY}
CFG={'variant':'noexist-2022-62-native-v1'}
NS='vn_noexist:'
MiB=1024**2

def need(ok):
    if not ok:
        raise GameAssetError('layout','Unexpected Naninovel native data, bounds or edit')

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
        # 2022.3 field layout validated against every serialized texture.
        item=texture.describe(prefix,'2022.3.62f2',size,allow_blocks=True,allow_bc7=True,allow_streaming_mipmaps=True)
        return replace(item,unity_version=UNITY)

class Raw(Layout,ns.NoSleepAllRaw):
    codec_id=NS+'raw'
    variant='noexist-raw-v1'

class Bc1(Layout,ns.NoSleepAllBc1):
    codec_id=NS+'bc1'
    variant='noexist-bc1-v1'

class Bc3(Layout,ns.NoSleepAllBc3):
    codec_id=NS+'bc3'
    variant='noexist-bc3-v1'

class Bc7(Layout,ns.NoSleepAllBc7):
    codec_id=NS+'bc7'
    variant='noexist-bc7-v1'

IMAGES=(Raw,Bc1,Bc3,Bc7)


from plugins.vn_unity_container.circus_storage import HEADER, STORAGE, NODE, pack, BLOCK
from plugins.vn_unity_container.projection import Projection

MAIN=ROOT+'data.unity3d'
class Storage(MermaidLargeBundle):
    storage_read_limit=BLOCK
    @staticmethod
    def engine_version(player,engine):
        need((player,engine)==(b'5.x.x',UNITY.encode()))
        return (2022,3,62)

    def _decode(self,raw,expected,method,limit):
        # Both Unity LZ4 compression levels use the same block grammar.
        return super()._decode(raw,expected,3 if method==2 else method,limit)

    def inspect(self,src,config=CONFIG):
        idx=self._inspect(src,CONFIG,private_node_limit=4*1024*MiB)
        s=idx.state
        need((s.format,s.flags)==(8,579) and not any(s.metadata[:16]+s.header_padding+s.data_padding))
        need(tuple(n.name for n in s.nodes)==(b'globalgamemanagers',b'Resources/unity_builtin_extra',
                b'globalgamemanagers.assets',b'sharedassets0.assets',b'level0',b'resources.assets',b'resources.assets.resS'))
        need(all(b.flags in (0,2,3) and b.expanded<=BLOCK for b in s.blocks))
        need(s.nodes[5].offset+s.nodes[5].size==s.nodes[6].offset and s.nodes[6].size==4143647744)
        return idx

    def write(self,src,idx,patches,tail,out):
        self._output(src,out)
        state=idx.state
        if not patches and not tail:
            for chunk in self._blocks(src,0,state.size):_write(out,chunk)
            return
        patches.sort(key=lambda p:p.start)
        need(all(0<=p.start<p.end<=state.expanded for p in patches))
        need(all(a.end<=b.start for a,b in zip(patches,patches[1:])))
        cut=state.nodes[6].offset
        rows=[]
        parts=[]
        pieces=BytesIO()
        def add(value):
            if not value:return
            compressed=pack(value)
            need(self._decode(compressed,len(value),3,BLOCK)==value)
            rows.append((len(value),len(compressed),3))
            parts.append((pieces,pieces.tell(),len(compressed)))
            pieces.write(compressed)
        k=0
        inserted=False
        for b in state.blocks:
            self._check()
            a=b.virtual
            z=a+b.expanded
            while k<len(patches) and patches[k].end<=a:k+=1
            if (k<len(patches) and patches[k].start<z) or (tail and a<=cut<z):
                buf=bytearray(self.block(src,b))
                for p in patches[k:]:
                    if p.start>=z:break
                    begin,end=max(a,p.start),min(z,p.end)
                    buf[begin-a:end-a]=read(p.stream,p.offset+begin-p.start,end-begin)
                if tail and a<=cut<z:
                    need(not inserted)
                    buf[cut-a:cut-a]=tail
                    inserted=True
                for t in range(0,len(buf),BLOCK):add(bytes(buf[t:t+BLOCK]))
            else:
                rows.append((b.expanded,b.stored,b.flags))
                parts.append((src,b.physical,b.stored))
        need(inserted==bool(tail) and len(rows)<=100000)
        nodes=list(state.nodes)
        nodes[5]=replace(nodes[5],size=nodes[5].size+len(tail))
        nodes[6]=replace(nodes[6],offset=cut+len(tail))
        meta=(bytes(16)+struct.pack('>I',len(rows))+b''.join(STORAGE.pack(*r) for r in rows)+
             struct.pack('>I',len(nodes))+b''.join(NODE.pack(n.offset,n.size,n.flags)+n.name+b'\0' for n in nodes))
        compressed=pack(meta)
        start=len(state.prefix)+len(state.header_padding)+len(compressed)
        padding=bytes(-start%16)
        total=start+len(padding)+sum(p[2] for p in parts)
        prefix=bytearray(state.prefix)
        HEADER.pack_into(prefix,state.size_field,total,len(compressed),len(meta),state.flags)
        preamble=bytes(prefix)+state.header_padding+compressed+padding
        proj=Projection([(preamble,0,len(preamble)),*parts])
        verified=self.inspect(proj)
        need(verified.state.nodes==tuple(nodes) and verified.state.expanded==state.expanded+len(tail))
        for chunk in self._blocks(proj,0,total):_write(out,chunk)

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

TOKENS=re.compile(r'\[[^\[\]\n]+\]|<[^<>\n]+>|\{[^{}]*\}|\\[nrt]|[\r\n{}<>]')
class Text:
    version='1.0.0'
    api_version=1
    format_id=NS+'english'

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CFG:
            raise FormatError('config','Select exact Naninovel English text')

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
            if (not isinstance(text,str) or not text.strip() or (text.lstrip().startswith((';','#')) and not item.source.lstrip().startswith((';','#'))) or '\0' in text or len(text.encode('utf8'))>65536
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


def authors(scripts):
    refs=defaultdict(list)
    markers={}
    for tag in ('PrintText','AddChoice','CustomAddChoice'):
        assembly='Assembly-CSharp' if tag=='CustomAddChoice' else 'Elringus.Naninovel.Runtime'
        markers[tag]=re.compile(re.escape(encode(tag)+encode('Naninovel.Commands')+encode(assembly)))
    stats=Counter()
    for name,x in scripts.items():
        anchor=encode(name)
        for tag,pattern in markers.items():
            for match in pattern.finditer(x):
                i=match.end()
                candidates=[]
                # Three bounded forms of the base command and condition.
                for skip in (48,80,96,104):
                    j=i+skip
                    if x[j:j+len(anchor)]!=anchor:continue
                    j+=len(anchor)
                    if u(x,j+8)!=1 or not 1<=u(x,j+12)<=32:continue
                    key,j=st(x,j+12)
                    if not re.fullmatch(r'~?[a-z0-9]+',key):continue
                    if x[j:j+len(anchor)]!=anchor:continue
                    j+=len(anchor)
                    if x[j+12:j+12+len(encode(key))]!=encode(key):continue
                    j+=12+len(encode(key))+8
                    need(x[j:j+len(anchor)]==anchor)
                    actor=''
                    if tag=='PrintText':
                        actor,h=st(x,j+len(anchor)+32)
                        need(u(x,h)==int(bool(actor)) and len(actor)<=80 and (not actor or actor.isprintable()))
                    candidates.append((key,actor))
                need(len(candidates)==1)
                key,actor=candidates[0]
                refs[name,key].append((tag,actor))
                stats[tag]+=1
    need(stats=={'PrintText':1502,'AddChoice':820,'CustomAddChoice':1} and len(refs)==2076)
    return refs

def role(name,key):
    if name=='Script':
        match=re.fullmatch(r'G_END\d+_(Player|Character)Text\d+',key)
        if match:return match[1]
    return None

def localization(n,t,refs):
    """Ordinary English localization syntax. Keep comments and key spelling."""
    lines=t.splitlines(keepends=True)
    pointer=0
    script='naninovel script' in lines[0]
    active=None
    for line in lines:
        at=pointer
        pointer+=len(line)
        s=line.rstrip('\r\n')
        if not s.strip() or s.startswith(';'):continue
        if script:
            if s.startswith('# '):
                active=s[2:].strip()
                need((n,active) in refs)
                continue
            need(active is not None)
            usage=refs[n,active]
            actors=list(dict.fromkeys(actor for tag,actor in usage if actor))
            tag='print' if any(k=='PrintText' for k,_ in usage) else 'choice'
            # One field can be used by multiple native commands.
            yield at,at+len(s),tag,' / '.join(actors) or None
        else:
            key,sep,text=s.partition(':')
            need(sep and key)
            if not text.strip():continue
            yield at+len(s)-len(text.lstrip()),at+len(s),'managed',role(n,key)

def text_nodes(reader,streams,cabs,edit=None):
    rows=[]
    named={}
    scripts={}
    selected={}
    native={}
    ui={}
    roles={}
    project=set()
    def raw(j,m):
        r=m.state
        return read(streams[j],cabs[j].state.data_offset+r.relative_offset,r.size)
    for m in cabs[2].members:
        if m.state.class_id==115:named[m.state.path_id]=st(raw(2,m),0)[0]
    for m in cabs[5].members:
        r=m.state
        if r.class_id==49:
            x=raw(5,m)
            n,i=st(x,0)
            if n=='Chars' or b'to English <en> localization document for' not in x[i+4:i+125]:continue
            t,end=st(x,i)
            need(end==len(x) and n not in selected)
            selected[n]=(m,t,i,x)
        elif r.class_id==114:
            x=raw(5,m)
            script=named.get(struct.unpack_from('<q',x,20)[0])
            if script=='Script':
                name,_=st(x,28)
                need(name not in scripts)
                scripts[name]=x
            elif script=='ProjectResources':
                i=52
                for _ in range(u(x,48)):
                    name,i=st(x,i)
                    kind,i=st(x,i)
                    if '/en/Text/' in name and kind.startswith('UnityEngine.TextAsset'):
                        project.add(name.split('/')[-1])
                need(i==len(x))
            elif script in ('ManagedTextProvider','TextMeshProUGUI','Text','NaninovelTMProText'):
                author=None
                tag='initial'
                if script=='ManagedTextProvider':
                    n,i=st(x,32)
                    key,i=st(x,i)
                    author=role(n,key)
                    tag='fallback'
                else:i=144 if script=='Text' else 88
                t,j=st(x,i)
                if script=='Text':need(j==len(x))
                if t.strip():
                    ui[m.key]=(i,j,len(rows),x)
                    rows.append([tag,author,t])
    need(len(scripts)==20 and len(project)==31 and set(selected)==project)
    refs=authors(scripts)
    matched=set()
    for name,(m,t,i,x) in selected.items():
        spans=[]
        for a,b,tag,actor in localization(name,t,refs):
            spans.append((a,b,len(rows)))
            rows.append([tag,actor,t[a:b]])
        native[m.key]=(spans,t,i,x)
        if name in scripts:
            matched.update((name,k) for k in re.findall(r'(?m)^# (\S+)',t))
    need(matched==set(refs))
    baseline=dump(rows)
    if edit is None or baseline==edit:return baseline,{}
    changed=projected(rows,edit)
    changes={}
    for k,(spans,t,i,x) in native.items():
        parts=[]
        start=0
        for a,b,r in spans:
            if changed[r][2]!=rows[r][2]:
                parts.extend([t[start:a],changed[r][2]])
                start=b
        if parts:changes[k]=x[:i]+encode(''.join(parts+[t[start:]]))
    for k,(i,j,r,x) in ui.items():
        if changed[r][2]!=rows[r][2]:
            changes[k]=x[:i]+encode(changed[r][2])+x[j:]
    return baseline,changes


class Archive:
    api_version=1
    version='1.0.0'
    batch_read_api_version=1
    can_write=True
    codec_id=NS+'native'

    def __init__(self,cancellation=None):
        self.b=Storage(cancellation)
        self.s=serialized.SerializedArchiveCodec(cancellation)

    def validate_config(self,config):
        need(isinstance(config,Mapping) and dict(config)==CFG)

    def nodes(self,src):
        outer=self.b.inspect(src)
        reader=RangeReader(src,self.b,outer)
        streams={i:NodeStream(reader,n) for i,n in enumerate(outer.state.nodes) if n.flags==4}
        cabs={i:self.s.inspect(s,SER) for i,s in streams.items()}
        return outer,reader,streams,cabs

    def inspect(self,src,config):
        self.validate_config(config)
        need(0<_size(src)<=1024*MiB)
        digest=sha256()
        for chunk in self.s.blocks(src,0,_size(src)):digest.update(chunk)
        outer,reader,streams,cabs=self.nodes(src)
        text,_=text_nodes(reader,streams,cabs)
        members=[ArchiveMember('english','english/localized.txt',len(text),('txt',0,sha256(text).digest()))]
        ranges=[]
        empty=0
        for j,cab in cabs.items():
            for m in cab.members:
                r=m.state
                if r.class_id!=28:continue
                start=cab.state.data_offset+r.relative_offset
                x=read(streams[j],start,min(r.size,73728))
                name,pos=st(x,0)
                if u(x,pos+8)==0 and u(x,pos+12)==0:
                    empty+=1
                    continue
                lay=Layout.describe_texture(x,UNITY,r.size)
                prefix=lay.prefix[:-4]+struct.pack('<I',lay.byte_count)
                if not lay.stream_path:
                    address=outer.state.nodes[j].offset+start+lay.pixel_offset
                else:
                    resource=outer.state.nodes[6]
                    need(lay.stream_path=='resources.assets.resS' and lay.stream_offset+lay.byte_count<=resource.size)
                    address=resource.offset+lay.stream_offset
                family={10:'bc1',12:'bc3',25:'bc7'}.get(lay.native_format,'raw')
                key=f'cab{j}-o{r.ordinal:06d}'
                members.append(ArchiveMember(key,f'{family}/{key}.texture2d',len(prefix)+lay.byte_count,
                            ('img',address,prefix)))
                ranges.append((address,address+lay.byte_count))
        ranges.sort()
        need(len(ranges)==1072 and empty==37 and all(a[1]<=b[0] for a,b in zip(ranges,ranges[1:])))
        return ArchiveIndex(self.codec_id,tuple(members),digest.digest())

    def capture(self,src,index,config):
        fresh=self.inspect(src,config)
        need(type(index) is ArchiveIndex and fresh==index and fresh.state==index.state
             and all(a.state==b.state for a,b in zip(index.members,fresh.members,strict=True)))
        return fresh

    def read_member(self,src,index,key,output,config):
        @contextmanager
        def opened(_):
            yield output
        self.read_members(src,index,(key,),opened,config)

    def read_members(self,src,index,keys,open_output,config):
        fresh=self.capture(src,index,config)
        need(type(keys) is tuple and len(keys)==len(set(keys)))
        outer,reader,streams,cabs=self.nodes(src)
        for key in keys:
            m=fresh.member(key)
            kind,at,header=m.state
            with open_output(key) as out:
                need(not _aliases(src,out))
                if kind=='txt':
                    text,_=text_nodes(reader,streams,cabs)
                    need(sha256(text).digest()==header)
                    emit(out,text)
                else:
                    emit(out,header)
                    n=m.size-len(header)
                    for i in range(0,n,65536):_write(out,reader.read(at+i,min(n-i,65536)))

    def rebuild(self,src,index,replacements,out,config):
        fresh=self.capture(src,index,config)
        need(not _aliases(src,out))
        outer,reader,streams,cabs=self.nodes(src)
        patches=[]
        tail=bytearray()
        for key,body in replacements.items():
            need(not _aliases(body,out) and not _aliases(body,src))
            m=fresh.member(key)
            kind,at,header=m.state
            if kind=='img':
                need(_size(body)==m.size and read(body,0,len(header))==header)
                patches.append(Patch(at,at+m.size-len(header),body,len(header)))
            elif kind=='txt':
                need(_size(body)<32*MiB)
                _,changes=text_nodes(reader,streams,cabs,read(body,0,_size(body)))
                if not changes:continue
                state=cabs[5].state
                prefix=bytearray(state.prefix)
                need(state.format==22)
                for k,data in changes.items():
                    r=cabs[5].member(k).state
                    need(r.class_id in (49,114))
                    tail.extend(bytes(-(state.size+len(tail))%8))
                    struct.pack_into('<Q',prefix,r.offset_field,state.size+len(tail)-state.data_offset)
                    struct.pack_into('<I',prefix,r.size_field,len(data))
                    tail.extend(data)
                tail.extend(bytes(-len(tail)%8))
                need(len(tail)<32*MiB)
                struct.pack_into('>Q',prefix,24,state.size+len(tail))
                begin=outer.state.nodes[5].offset
                patches.append(Patch(begin,begin+len(prefix),BytesIO(prefix),0))
        self.b.write(src,outer,patches,tail,out)

def setup(context):
    context.register_archive_codec(Archive())
    context.register_format(Text())
    for codec in IMAGES:
        context.register_image_codec(codec())
