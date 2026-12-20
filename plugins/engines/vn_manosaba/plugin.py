# SPDX-License-Identifier: GPL-3.0-only
"""Manosaba exact Windows 6000.0.48f1. Static file access only."""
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
if __package__:
    from .ui_plan import UI
else:
    from ui_plan import UI
from plugins.vn_unity_container.snapshot import same

UNITY='6000.0.48f1'
ROOT='manosaba_Data/'
AA=ROOT+'StreamingAssets/aa/'
CAT=AA+'catalog.bin'
HASH=AA+'catalog.hash'
SET=AA+'settings.json'
SER={'variant':serialized.VARIANT,'unity_version':UNITY}
CFG={'variant':'mano-6000-48-native-v1'}
NS='vn_manosaba:'
MiB=1024**2

def need(ok):
    if not ok:
        raise GameAssetError('layout','Unexpected Manosaba native data, bounds or edit')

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
    variant='mano-raw-v1'

class Bc1(Layout,ns.NoSleepAllBc1):
    codec_id=NS+'bc1'
    variant='mano-bc1-v1'

class Bc3(Layout,ns.NoSleepAllBc3):
    codec_id=NS+'bc3'
    variant='mano-bc3-v1'

class Bc7(Layout,ns.NoSleepAllBc7):
    codec_id=NS+'bc7'
    variant='mano-bc7-v1'

IMAGES=(Raw,Bc1,Bc3,Bc7)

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

def encode(s):
    v=s.encode('utf8')
    return struct.pack('<I',len(v))+v+bytes(-len(v)%4)

def dump(items):
    return json.dumps(items,ensure_ascii=False,separators=(',',':')).encode('utf8')

TOKENS=re.compile(r'%[A-Z_]+%|\[[^\]\n]+\]|<[^<>\n]+>|\{[^{}]*\}|\\[nrt]|[\r\n{}<>]')
class Text:
    version='1.0.0'
    api_version=1
    format_id=NS+'japanese'

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=CFG:
            raise FormatError('config','Select exact Manosaba Japanese text')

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


class Census(CatalogueBase):
 def __init__(self,x):
  self.raw=x;self.strings={};self.string_bytes=0
  magic,ver,self.keys,*_=self.values(0,'8I')
  need((magic,ver)==(0x0de38942,2) and len(x)==5529450)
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
        need(path.startswith(head) and flags==4 and not crc and off not in offsets)
        offsets.add(off)
        paths[AA+'StandaloneWindows64/'+path[len(head):]]=(size,off+12)
    need(len(paths)==457)
    return paths

class Crunch(NativeCrunchImage):
    codec_id=NS+'crn'
    variant=CRUNCH

def imagefmt(cls):
    return {'variant':CRUNCH} if cls is Crunch else {'variant':cls.variant,'unity_version':UNITY}

def family(x,position,size):
    name,p=st(x,0)
    w,h,b,a,t,mips=struct.unpack_from('<6I',x,p+4)
    if not w and not h:return
    if t not in (28,29,26,63) and not (t==25 and mips==1):
        lay=Layout.describe_texture(x[:73728],UNITY,size)
        prefix=lay.prefix[:-4]+struct.pack('<I',lay.byte_count)
        fam={10:'bc1',12:'bc3',25:'bc7'}.get(lay.native_format,'raw')
        yield fam,lay.stream_path,lay.stream_offset if lay.stream_path else position+lay.pixel_offset,lay.byte_count,prefix,None
        return
    need(not a and mips==1 and not u(x,p+88) and not u(x,p+84))
    offset,amount=struct.unpack_from('<QI',x,p+92)
    path,j=st(x,p+104)
    need(amount==b and path and j==size)
    if t in (28,29):
        yield 'crn',path,offset,amount,b'',(position+p+12,position+p+92,w,h,t)
    elif t==25:
        need(w in (4096,8192) and h%1024==0 and b==w*h)
        # Native BC7 block rows are independent, keep each strip 1024 px tall.
        for start in range(0,h,1024):
            head=bytearray(x[:p+92])
            struct.pack_into('<II',head,p+8,1024,w*1024)
            struct.pack_into('<I',head,p+88,w*1024)
            yield 'bc7',path,offset+w*start,w*1024,bytes(head),None
    elif t==26:
        need(b==w*h//2 and w%4==h%4==0)
        head=bytearray(x[:p+92])
        struct.pack_into('<I',head,p+20,12)
        for pos in (p+12,p+88):struct.pack_into('<I',head,pos,b*2)
        yield 'bc3',path,offset,b,bytes(head),'bc4'
    else:
        need(t==63 and b==w*h)
        head=bytearray(x[:p+92])
        struct.pack_into('<I',head,p+20,1)
        struct.pack_into('<I',head,p+88,b)
        yield 'raw',path,offset,b,bytes(head),None

def as_bc3(x):
    # BC4_UNORM is the alpha block encoding of BC3. Keep the synthetic
    # white colour plane immutable and recover only the edited alpha bytes.
    return b''.join(x[i:i+8]+b'\xff\xff\xff\xff\x00\x00\x00\x00' for i in range(0,len(x),8))

def patch(start,b):
    return Patch(start,start+len(b),BytesIO(b),0)

def write_bundle(codec,stream,outer,patches,extras,out):
    if not extras:
        codec.rebuild_blocks(stream,outer.state,sorted(patches,key=lambda p:p.start),out)
        return
    state=outer.state
    need(len(extras)==1 and 1 in extras and state.nodes[1].name.endswith(b'.resS'))
    extra=extras[1]
    add_at=state.nodes[1].offset+state.nodes[1].size
    nodes=list(state.nodes)
    nodes[1]=replace(nodes[1],size=nodes[1].size+len(extra))
    for j in range(2,len(nodes)):nodes[j]=replace(nodes[j],offset=nodes[j].offset+len(extra))
    patches.sort(key=lambda p:p.start)
    need(all(a.end<=b.start for a,b in zip(patches,patches[1:])))
    need(all(0<=p.start<p.end<=state.expanded for p in patches))
    rows=[];parts=[];storage=BytesIO();k=0
    for b in state.blocks:
        a=b.virtual;z=a+b.expanded
        while k<len(patches) and patches[k].end<=a:k+=1
        if (k<len(patches) and patches[k].start<z) or a<add_at<=z:
            buf=bytearray(codec.block(stream,b))
            for p in patches[k:]:
                if p.start>=z:break
                begin,end=max(a,p.start),min(z,p.end)
                buf[begin-a:end-a]=read(p.stream,p.offset+begin-p.start,end-begin)
            if a<add_at<=z:buf[add_at-a:add_at-a]=extra
            for i in range(0,len(buf),BLOCK):
                chunk=bytes(buf[i:i+BLOCK]);compressed=pack(chunk)
                need(codec._decode(compressed,len(chunk),3,BLOCK)==chunk)
                rows.append((len(chunk),len(compressed),3))
                parts.append((storage,storage.tell(),len(compressed)))
                storage.write(compressed)
        else:
            rows.append((b.expanded,b.stored,b.flags))
            parts.append((stream,b.physical,b.stored))
    meta=(bytes(16)+struct.pack('>I',len(rows))+b''.join(STORAGE.pack(*r) for r in rows)+
        struct.pack('>I',len(nodes))+b''.join(NODE.pack(n.offset,n.size,n.flags)+n.name+b'\0' for n in nodes))
    compressed=pack(meta)
    start=len(state.prefix)+len(state.header_padding)+len(compressed)
    prefix=bytearray(state.prefix)
    padding=bytes(-start%16)
    total=start+len(padding)+sum(p[2] for p in parts)
    HEADER.pack_into(prefix,state.size_field,total,len(compressed),len(meta),state.flags)
    preamble=bytes(prefix)+state.header_padding+compressed+padding
    proj=Projection([(preamble,0,len(preamble)),*parts])
    need(codec.inspect(proj).state.nodes==tuple(nodes))
    for chunk in codec._blocks(proj,0,total):_write(out,chunk)


def enc(s):
 b=s.encode()
 return struct.pack('<I',len(b))+b+bytes(-len(b)%4)
def placements(path,x,keys,begin):
 positions=defaultdict(list)
 audit=Counter()
 for tag in ('PrintTextModified','PrintDebateText','AddChoice'):
  marker=enc(tag)+(enc('Naninovel.Commands')+enc('Elringus.Naninovel.Runtime') if tag=='AddChoice' else enc('WitchTrials.Views')+enc('Assembly-CSharp'))
  for occurrence in re.finditer(re.escape(marker),x[begin:]):
   p=begin+occurrence.end()
   want=enc(path)
   q=x.find(want,p,p+512)
   ok=False
   while q>=0:
    try:
     key,j=st(x,q+len(want)+16)
     if key in keys and x[j:j+len(want)]==want:
      k,n=st(x,j+len(want)+20)
      if k==key and x[n+8:n+8+len(want)]==want:
       i=n+8+len(want)+32
       label='' if tag=='AddChoice' else st(x,i)[0]
       positions[key].append((tag,label))
       audit[tag,q-p]+=1
       ok=True;break
    except (AssertionError,UnicodeError,struct.error):pass
    q=x.find(want,q+1,p+512)
   if not ok:audit[tag,'fail']+=1
 return positions,audit

def auth_table(x):
    _,i=st(x,28)
    n=u(x,i);i+=4
    result=set()
    for _ in range(n):
        actor,i=st(x,i)
        result.add(actor)
        need(u(x,i)==4)
        i+=4
        for expected in [0,2,3,1]:
            need(u(x,i)==expected)
            _,i=st(x,i+4)
    need(i==len(x) and len(result)==31)
    return result

def text_nodes(cab,index,authors,edit=None):
    rows=[];slots=defaultdict(list);old={}
    def add(m,x,i,kind,actor=None):
        value,end=st(x,i)
        if value.strip():
            old[m.key]=x
            slots[m.key].append((i,end,len(rows)))
            rows.append([kind,actor,value])
        return end
    for m in index.members:
        r=m.state
        if r.class_id not in (49,114):continue
        pos=index.state.data_offset+r.relative_offset
        x=cab[pos:pos+r.size]
        if r.class_id==49:
            n,i=st(x,0)
            if n not in ('DefaultUI','CustomUI','Locales','CharacterNames'):continue
            t,j=st(x,i)
            need(j==len(x))
            pieces=[]
            for line in t.splitlines(keepends=True):
                key,sep,text=line.rstrip('\r\n').partition(':')
                if not sep or not text.strip():
                    pieces.append(line)
                    continue
                value=text.lstrip()
                pieces.extend((line[:len(key)+1+len(text)-len(value)],len(rows),line[len(key)+1+len(text):]))
                rows.append(['managed',None,value])
            old[m.key]=x
            slots[m.key].append((i,j,pieces))
        elif x[20:28].hex()=='eae1615762bf9074':
            name,i=st(x,28)
            path,i=st(x,i)
            n=u(x,i);i+=4
            keys=[];values=[]
            for _ in range(n):
                key,i=st(x,i)
                keys.append(key)
            need(n==len(set(keys))==u(x,i) and n<=4096)
            i+=4
            for _ in range(n):
                t,j=st(x,i)
                values.append((t,i))
                i=j
            labels,_=placements(path,x,set(keys),i)
            for key,(t,at) in zip(keys,values,strict=True):
                uses=labels[key]
                if not uses:
                    if key.startswith('Toast_'):kind='toast'
                    else:
                        need(name=='Debug_Trial' and t in ('@spawn ',' params:','<br>','@despawn '))
                        continue
                    actor=None
                else:
                    kinds={q for q,_ in uses}
                    need(len(kinds)==1)
                    typ,=kinds
                    actors={actor for _,actor in uses if actor}
                    need(len(actors)<=1)
                    actor=next(iter(actors),None)
                    kind='print'
                    if typ=='PrintDebateText':
                        match=re.fullmatch(r'.+_([A-Za-z]+)\d+',key)
                        need(match and match[1] in authors)
                        actor=match[1]
                        kind='debate'
                    elif typ=='AddChoice':kind='choice'
                    elif not actor and name=='Act02_Chapter05_Adv08':
                        match=re.fullmatch(r'0205Adv08_(Ema02[789]|Hiro01[67])',key)
                        if match:
                            actor=match[1][:-3]
                            need(actor in authors)
                        else:
                            need('Narrative' in key)
                            kind='narrative'
                    elif not actor:
                        need('Narrative' in key or name.startswith('Debug'))
                        kind='narrative' if 'Narrative' in key else 'debug'
                add(m,x,at,kind,actor)
        elif str(r.path_id) in UI:
            i=0
            for delta in UI[str(r.path_id)]:i=add(m,x,i+delta,'interface')
    if not rows:return None,{}
    baseline=dump(rows)
    if edit is None or baseline==edit:return baseline,{}
    changes={}
    after=projected(rows,edit)
    for k,spans in slots.items():
        x=old[k]
        pieces=[]
        begin=0
        for a,b,r in spans:
            if type(r)==list:
                text=''.join(v if type(v)==str else after[v][2] for v in r)
            else:text=after[r][2]
            if text!=st(x,a)[0]:
                pieces.extend([x[begin:a],encode(text)])
                begin=b
        if pieces:changes[k]=b''.join(pieces+[x[begin:]])
    return baseline,changes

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

    def author_table(self,sources):
        src=sources[AA+'StandaloneWindows64/general-data_assets_all.bundle']
        outer=self.b.inspect(src)
        reader=RangeReader(src,self.b,outer)
        node=outer.state.nodes[0]
        cab=read(NodeStream(reader,node),0,node.size)
        index=self.s.inspect(BytesIO(cab),SER)
        for m in index.members:
            r=m.state
            if r.class_id==114:
                at=index.state.data_offset+r.relative_offset
                x=cab[at:at+r.size]
                if st(x,28)[0]=='AuthorData':return auth_table(x)
        need(False)

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        need(3<len(sources)<=450 and {CAT,HASH,SET}<=set(sources))
        hashes=[]
        for name,f in sorted(sources.items()):
            need(name.startswith(ROOT) and _size(f)<=512*MiB)
            digest=sha256()
            for chunk in self.s.blocks(f,0,_size(f)):digest.update(chunk)
            hashes.append((name,digest.digest()))
        cat=read(sources[CAT],0,_size(sources[CAT]))
        need(fingerprint(cat)==read(sources[HASH],0,32))
        info=json.loads(read(sources[SET],0,_size(sources[SET])))
        loc,=info['m_CatalogLocations']
        need(info['m_AddressablesVersion']=='2.4.6' and not loc['m_Dependencies']
            and loc['m_InternalId']=='{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.bin')
        catalog=options(cat)
        authors=self.author_table(sources)
        members=[];ranges=defaultdict(list)
        for ordinal,(name,_) in enumerate(hashes):
            src=sources[name]
            if name.endswith('.bundle'):
                outer=self.b.inspect(src)
                need(name in catalog and catalog[name][0]==_size(src))
                reader=RangeReader(src,self.b,outer)
                nodes={node.name.decode():node for node in outer.state.nodes}
                cabs=[(i,x.offset,read(NodeStream(reader,x),0,x.size)) for i,x in enumerate(outer.state.nodes) if x.flags==4]
            elif name.endswith('.assets'):
                cabs=[(0,0,read(src,0,_size(src)))]
                nodes=None
            else:
                need(name in (CAT,HASH,SET) or name.endswith('.resS'))
                continue
            for j,offset,cab in cabs:
                state=self.s.inspect(BytesIO(cab),SER)
                pre=f'f{ordinal:03d}-s{j:02d}'
                raw,_=text_nodes(cab,state,authors)
                if raw:
                    members.append(ArchiveMember(pre+'-text','jp/'+pre+'.txt',len(raw),
                        ('txt',name,j,sha256(raw).digest(),None)))
                for m in state.members:
                    r=m.state
                    if r.class_id!=28:continue
                    start=state.state.data_offset+r.relative_offset
                    x=cab[start:start+r.size]
                    for k,(fam,stream,pos,size,header,special) in enumerate(family(x,start+offset,len(x))):
                        file=name
                        if not stream:
                            addr=pos
                        elif nodes is None:
                            file=name+'.resS'
                            need(stream==PurePosixPath(file).name and file in sources)
                            addr=pos
                            need(addr+size<=_size(sources[file]))
                        else:
                            res=nodes[stream.rsplit('/',1)[-1]]
                            need(res.flags==0 and pos+size<=res.size)
                            addr=res.offset+pos
                        key=pre+f'-o{r.ordinal:06d}-p{k:02d}'
                        ranges[file].append((addr,addr+size))
                        members.append(ArchiveMember(key,f'{fam}/{key}.texture2d',
                            len(header)+size*(2 if special=='bc4' else 1),('img',file,addr,header,special)))
        for seq in ranges.values():
            seq.sort()
            need(all(a[1]<=b[0] for a,b in zip(seq,seq[1:])))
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

    def get_text(self,src,index,j,authors,edits=None):
        node=index.state.nodes[j]
        stream=NodeStream(RangeReader(src,self.b,index),node)
        cab=read(stream,0,_size(stream))
        snap=self.s.inspect(BytesIO(cab),SER)
        raw,changes=text_nodes(cab,snap,authors,edits)
        return raw,append_objects(cab,snap,changes)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        fresh=self.capture(sources,index,config,context)
        need(type(keys) is tuple and len(keys)==len(set(keys)))
        active=None
        authors=self.author_table(sources)
        for key in keys:
            m=fresh.member(key)
            kind,file,at,header,special=m.state
            if active!=file:
                src=sources[file]
                outer=self.b.inspect(src) if file.endswith('.bundle') else None
                if outer:reader=RangeReader(src,self.b,outer)
                active=file
            with open_output(key) as out:
                need(not any(_aliases(out,f) for f in sources.values()))
                if kind=='txt':
                    raw,_=self.get_text(src,outer,at,authors)
                    need(sha256(raw).digest()==header)
                    emit(out,raw)
                else:
                    emit(out,header)
                    n=(m.size-len(header))//(2 if special=='bc4' else 1)
                    for i in range(0,n,32768):
                        size=min(n-i,32768)
                        x=reader.read(at+i,size) if outer else read(src,at+i,size)
                        _write(out,as_bc3(x) if special=='bc4' else x)

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh=self.capture(sources,index,config,context)
        need(set(outputs)==set(sources))
        for i,out in enumerate(outputs.values()):
            need(not any(_aliases(out,f) for f in (*sources.values(),*replacements.values(),*tuple(outputs.values())[:i])))
        byfile=defaultdict(list)
        jumps=defaultdict(list)
        additions=defaultdict(bytearray)
        for key,body in replacements.items():
            m=fresh.member(key)
            kind,file,_,header,special=m.state
            if type(special)==tuple and not file.endswith('.bundle'):
                complete,offset,w,h,t=special
                new=read(body,0,_size(body))
                info,_=native_crunch.unpack(new)
                need((info.width,info.height,info.native_format,info.levels)==(w,h,t,1))
                extra=additions[file]
                start=_size(sources[file])+len(extra)
                extra.extend(bytes(-start%16))
                start=_size(sources[file])+len(extra)
                extra.extend(new)
                jumps[file.removesuffix('.resS')].extend([patch(complete,struct.pack('<I',len(new))),
                                patch(offset,struct.pack('<QI',start,len(new)))])
            else:byfile[file].append((m,body))
        catalog=read(sources[CAT],0,_size(sources[CAT]))
        wire=options(catalog)
        cat=bytearray(catalog)
        authors=self.author_table(sources)
        for file,src in sources.items():
            if file in (CAT,HASH):continue
            if file not in byfile and file not in jumps:
                for chunk in self.s.blocks(src,0,_size(src)):_write(outputs[file],chunk)
                if file in additions:emit(outputs[file],bytes(additions[file]))
                continue
            outer=self.b.inspect(src) if file.endswith('.bundle') else None
            patches=list(jumps.get(file,()))
            edits={};extras=defaultdict(bytearray)
            for m,body in byfile[file]:
                kind,_,at,header,special=m.state
                if kind=='txt':
                    edits[at]=read(body,0,_size(body))
                elif type(special)==tuple:
                    complete,offset,w,h,t=special
                    value=read(body,0,_size(body))
                    info,_=native_crunch.unpack(value)
                    need((info.width,info.height,info.native_format,info.levels)==(w,h,t,1))
                    resource=outer.state.nodes[1]
                    extra=extras[1]
                    extra.extend(bytes(-(resource.size+len(extra))%16))
                    start=resource.size+len(extra)
                    extra.extend(value)
                    patches.extend([patch(complete,struct.pack('<I',len(value))),
                                    patch(offset,struct.pack('<QI',start,len(value)))])
                else:
                    need(_size(body)==m.size and read(body,0,len(header))==header)
                    if special=='bc4':
                        x=read(body,len(header),m.size-len(header))
                        data=b''.join(x[i:i+8] for i in range(0,len(x),16))
                        need(as_bc3(data)==x)
                        patches.append(patch(at,data))
                    else:patches.append(Patch(at,at+m.size-len(header),body,len(header)))
            patches.sort(key=lambda p:p.start)
            if outer:
                result=BytesIO()
                write_bundle(self.b,src,outer,patches,extras,result)
                if edits:
                    mid=self.b.inspect(result)
                    updated={}
                    for j,edit in edits.items():
                        _,cab=self.get_text(result,mid,j,authors,edit)
                        updated[mid.members[j].key]=BytesIO(cab)
                    before=result
                    result=BytesIO()
                    self.b.rebuild(before,mid,updated,result,CONFIG)
                struct.pack_into('<I',cat,wire[file][1],_size(result))
                emit(outputs[file],result.getvalue())
            else:
                original=bytearray(read(src,0,_size(src)))
                end=0
                for p in patches:
                    need(end<=p.start<p.end<=len(original))
                    original[p.start:p.end]=read(p.stream,p.offset,p.end-p.start)
                    end=p.end
                if file in additions:original.extend(additions[file])
                emit(outputs[file],bytes(original))
        emit(outputs[CAT],bytes(cat))
        emit(outputs[HASH],fingerprint(bytes(cat)))

def setup(context):
    context.register_package_codec(Package())
    context.register_format(Text())
    for codec in (*IMAGES,Crunch):context.register_image_codec(codec())
