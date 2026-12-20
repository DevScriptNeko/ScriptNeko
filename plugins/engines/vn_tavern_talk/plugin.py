# SPDX-License-Identifier: GPL-3.0-only
"""Tavern Talk exact Windows 6000.0.68f1. Static file access only."""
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

UNITY='6000.0.68f1'
ROOT='Tavern Talk_Data/'
AA=ROOT+'StreamingAssets/aa/'
CAT=AA+'catalog.bin'
HASH=AA+'catalog.hash'
SET=AA+'settings.json'
SER={'variant':serialized.VARIANT,'unity_version':UNITY}
CFG={'variant':'tavern-6000-68-native-v1'}
NS='vn_tavern_talk:'
MiB=1024**2

def need(ok):
    if not ok:
        raise GameAssetError('layout','Unexpected Tavern Talk native data, bounds or edit')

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
    variant='tavern-raw-v1'

class Bc1(Layout,ns.NoSleepAllBc1):
    codec_id=NS+'bc1'
    variant='tavern-bc1-v1'

class Bc3(Layout,ns.NoSleepAllBc3):
    codec_id=NS+'bc3'
    variant='tavern-bc3-v1'

class Bc7(Layout,ns.NoSleepAllBc7):
    codec_id=NS+'bc7'
    variant='tavern-bc7-v1'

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
            raise FormatError('config','Select exact Tavern Talk English text')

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
    """Project verified fields together, so no DAT or actor sidecar is needed."""
    rows=[]
    slots=defaultdict(list)
    json_assets={}
    src={}
    actors={}
    def add(key,x,i,tag,speaker=None):
        value,k=st(x,i)
        if value.strip():
            slots[key].append((i,k,len(rows)))
            rows.append([tag,speaker,value])
            src[key]=x
        return k

    def records():
        for m in index.members:
            r=m.state
            if r.class_id not in (114,49):continue
            i=index.state.data_offset+r.relative_offset
            x=cab[i:i+r.size]
            if len(x)<32 and r.class_id==114:continue
            name,_=st(x,0 if r.class_id==49 else 28)
            yield m.key,x,name,r.class_id

    for key,x,n,c in records():
        if c==114 and n.startswith('Ntt_') and u(x,20)==2186:
            actor=st(x,84)[0]
            actors[x[44:52]]=actor
    for key,x,n,c in records():
        if c==49:
            if n not in ('dialog','journal'):continue
            _,off=st(x,0)
            original,end=st(x,off)
            need(end==len(x))
            data=json.loads(original)
            cells=[]
            for group,entries in ([('dialog',data)] if n=='dialog' else data.items()):
                for v in entries:
                    pos=3 if n=='dialog' else 1
                    if len(v)<=pos or not v[pos].strip():continue
                    cells.append((v,pos,len(rows)))
                    rows.append([n,(v[1] or None) if n=='dialog' else None,v[pos]])
            json_assets[key]=(x[:off],data,cells)
            continue
        script=u(x,20)
        if n.startswith('DFr_') and script in (644,1474,928):
            i=76
            for _ in range(3):_,i=st(x,i)
            actor=x[i:i+8]
            if script==1474:
                need(not any(actor))
                name='Innkeeper'
            else:
                need(actor in actors or not any(actor))
                name=actors.get(actor)
            add(key,x,i+28,'fragment',(labels or {}).get(n,name))
        elif n.startswith('Ntt_') and script in (528,570,650,724,1232,1560,1946,2186,2711,2974,3190,3348,3355,3454):
            i=76
            for _ in range(3):_,i=st(x,i)
            i+={1946:100,724:96,2974:96,2711:108,3454:76,3355:76}.get(script,92)
            # Internal slugs and recipe references are not localized fields.
            if script==2186:
                _,i=st(x,i)
                i=add(key,x,i,'alias')
                i+=8+8*u(x,i+4)
                for _ in range(7):
                    word,j=st(x,i)
                    if word not in ('-','?'):add(key,x,i,'character')
                    i=j
            else:
                count={528:3,2711:3,1946:3,3348:3,3190:1,3454:1}.get(script,2)
                for step in range(count):
                    if script==650 and step==1:i+=4
                    if (script,step) in ((1946,1),(3348,0)):
                        _,i=st(x,i)
                    else:
                        i=add(key,x,i,'entity')
        elif n.startswith('Hub_') and script in (1251,1871):
            _,i=st(x,76)
            _,i=st(x,i)
            for delta in ((180,144) if script==1871 else (184,192,148)):
                j=i+delta
                if j+4<=len(x) and 1<u(x,j)<=len(x)-j-4:
                    try:
                        sample,_=st(x,j)
                    except (UnicodeError,GameAssetError):continue
                    if sample and sample.isprintable():
                        for _ in range(3 if script==1871 else 1):
                            j=add(key,x,j,'day')
                        break
        elif x[20:28].hex()=='116b02bb1a9f4f05':
            add(key,x,44,'initial')
        elif n=='UI Texts_en':
            need(st(x,44)[0]=='en' and u(x,76)==174)
            i=80
            for _ in range(174):
                i=add(key,x,i+8,'ui')
                i+=4+8*u(x,i)
            need(i==6796 or i==len(x)-116)
        elif n=='GuestBookEntries':
            need(u(x,48)==194)
            i=52
            for _ in range(194):
                i=add(key,x,i,'guest')
            need(i==len(x))
        elif n=='WantedPosterConfiguration':
            need(u(x,124)==47)
            i=128
            for _ in range(47):
                i=add(key,x,i,'poster-name')
                i=add(key,x,i,'poster')
                i+=24
            need(i==len(x))
        elif x[20:28].hex()=='559c407684e6c467':
            add(key,x,88,'tmp')
    if not rows:return None,{}
    raw=dump(rows)
    if edit is None or raw==edit:return raw,{}
    changed=projected(rows,edit)
    replacements={}
    for key,spans in slots.items():
        x=src[key]
        pieces=[]
        begin=0
        for start,end,i in spans:
            if changed[i][2]==rows[i][2]:continue
            pieces.extend([x[begin:start],encode(changed[i][2])])
            begin=end
        if pieces:
            replacements[key]=b''.join(pieces+[x[begin:]])
    for key,(prefix,data,cells) in json_assets.items():
        dirty=False
        for v,pos,i in cells:
            if changed[i][2]!=rows[i][2]:
                v[pos]=changed[i][2]
                dirty=True
        if dirty:replacements[key]=prefix+encode(json.dumps(data,ensure_ascii=False,indent=2).replace('\n','\r\n'))
    return raw,replacements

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


class DlcSerialized(serialized.SerializedArchiveCodec):
    admitted_targets=(2,)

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

    def labels(self,sources):
        path=AA+'StandaloneWindows64/articy-localization_assets_all.bundle'
        src=sources[path]
        outer=self.b.inspect(src)
        node,=outer.state.nodes
        stream=NodeStream(RangeReader(src,self.b,outer),node)
        cab=read(stream,0,node.size)
        index=self.s.inspect(BytesIO(cab),SER)
        for m in index.members:
            r=m.state
            if r.class_id!=49:continue
            i=index.state.data_offset+r.relative_offset
            name,pos=st(cab,i)
            if name=='dialog':
                rows=json.loads(st(cab,pos)[0])
                names={r[0]:r[1] for r in rows if r and r[0].startswith('DFr_')}
                need(len(names)==17645 and all(names.values()))
                return names
        need(False)

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        need(3<len(sources)<=80 and {CAT,HASH,SET}<=set(sources))
        hashes=[]
        for name,f in sorted(sources.items()):
            need(name.startswith(ROOT) and _size(f)<=256*MiB)
            digest=sha256()
            for chunk in self.s.blocks(f,0,_size(f)):digest.update(chunk)
            hashes.append((name,digest.digest()))
        cat=read(sources[CAT],0,_size(sources[CAT]))
        need(fingerprint(cat)==read(sources[HASH],0,32))
        info=json.loads(read(sources[SET],0,_size(sources[SET])))
        loc,=info['m_CatalogLocations']
        need(info['m_AddressablesVersion']=='2.8.1' and not loc['m_Dependencies']
            and loc['m_InternalId']=='{UnityEngine.AddressableAssets.Addressables.RuntimePath}/catalog.bin')
        catalog=Catalog(cat)
        labels=self.labels(sources)
        members=[]
        for ordinal,(name,_) in enumerate(hashes):
            src=sources[name]
            if name.endswith('.bundle'):
                outer=self.b.inspect(src)
                if name.startswith(AA):
                    t=catalog.target(name)
                    need(t.size==_size(src) and (not t.crc or self.b.crc(src,outer)==t.crc))
                else:need(name.startswith(ROOT+'DLC/PirateCostume/'))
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
                parser=DlcSerialized() if name.startswith(ROOT+'DLC/PirateCostume/') else self.s
                state=parser.inspect(BytesIO(cab),SER)
                pre=f'f{ordinal:02d}-s{j:02d}'
                raw,_=text_nodes(cab,state,labels=labels)
                if raw:
                    members.append(ArchiveMember(pre+'-text','english/'+pre+'.txt',len(raw),
                        ('txt',name,j,sha256(raw).digest())))
                for m in state.members:
                    r=m.state
                    if r.class_id!=28:continue
                    start=state.state.data_offset+r.relative_offset
                    x=cab[start:start+r.size]
                    _,pos=st(x,0)
                    if u(x,pos+4)==0 and u(x,pos+8)==0:continue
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
        labels=self.labels(sources)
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
        labels=self.labels(sources)
        cat=bytearray(catalog)
        for file,src in sources.items():
            if file in (CAT,HASH):continue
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
                if file.startswith(AA):
                    t=wire.target(file)
                    value=self.b.crc(result,self.b.inspect(result)) if t.crc else 0
                    need(bool(value)==bool(t.crc))
                    struct.pack_into('<II',cat,t.crc_offset,value,_size(result))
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
        emit(outputs[CAT],bytes(cat))
        emit(outputs[HASH],fingerprint(bytes(cat)))


def setup(context):
    context.register_package_codec(Package())
    context.register_format(Text())
    for codec in IMAGES:
        context.register_image_codec(codec())
