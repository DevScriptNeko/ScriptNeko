"""Coupled OXENFREE scene choice text and graphics. SPDX-License-Identifier: GPL-3.0-only"""
from contextlib import ExitStack, nullcontext
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from struct import pack, unpack_from
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, NativePackageContext, Unit

from .archive import _size, _write
from .bundle_textures import NodeStream
from .freeze import configuration, mapping
from .oxenfree_bombshelter_alias import ChoiceBundle
from .oxenfree_dialogue import CONTROLS
from .oxenfree_large import OxenfreeLargeSceneArchive, Reader, SERIAL_CONFIG, VARIANT as IMAGE_VARIANT
from .oxenfree_scene_choices import CONFIG as CHOICE_CONFIG, OxenfreeSceneChoiceLiterals, is_key
from .snapshot import same


ID='vn_unity_container:oxenfree-scene-choice-families'
CONFIG={'variant':'oxenfree-unity6-scene-choice-families-v1'}
DOC='choices.json'
LIMIT=1024**2


def encode(records):
    return json.dumps(records,ensure_ascii=False,separators=(',',':')).encode('utf-8')


class ChoiceDocument:
    api_version,version,format_id=1,'1.0.0',ID

    @staticmethod
    def validate_config(config):
        if dict(configuration(config))!=CONFIG:
            raise FormatError('config','Expected OXENFREE scene choices')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or not 2<=len(raw)<=LIMIT:
            raise FormatError('limit','OXENFREE choice document exceeds its limit')
        try: rows=json.loads(raw)
        except ValueError as e:raise FormatError('variant','Invalid OXENFREE choice document') from e
        if (not isinstance(rows,list) or not rows or len(rows)>527 or any(
                not isinstance(r,list) or len(r)!=2 or any(type(v) is not str for v in r) for r in rows)
                or [r[0] for r in rows]!=[f'choice-{i:04}' for i in range(len(rows))]):
            raise FormatError('variant','Invalid OXENFREE choice row IDs')
        return Document(ID,raw,tuple(Unit(k,v,order=i) for i,(k,v) in enumerate(rows)),None)

    def render(self,doc,translations,config):
        base=self.parse(doc.raw,config)
        edits=mapping(translations,len(base.units))
        if not same(doc,base) or set(edits)-{u.key for u in base.units}:
            raise FormatError('snapshot','Invalid OXENFREE choice mapping')
        rows=[]
        for u in base.units:
            value=edits.get(u.key,u.source)
            if (type(value) is not str or not value.strip() or '\0' in value or is_key(value.strip())
                    or len(value.encode('utf-8'))>2048 or CONTROLS.findall(value)!=CONTROLS.findall(u.source)
                    or value[:len(value)-len(value.lstrip())]!=u.source[:len(u.source)-len(u.source.lstrip())]
                    or value[len(value.rstrip()):]!=u.source[len(u.source.rstrip()):]):
                raise FormatError('literal','OXENFREE choice edits must preserve markup and whitespace')
            rows.append((u.key,value))
        return encode(rows)


class FamilyBundle(ChoiceBundle):
    def __init__(self,scene,structure,cancellation):
        super().__init__(cancellation)
        self.scene=scene.encode('ascii')
        self.structure=tuple((name.encode('ascii'),flags) for name,flags in structure)


@dataclass(frozen=True)
class State:
    group: str
    document: bytes
    shadows: dict
    images: dict
    locale: str


class OxenfreeChoiceFamily:
    api_version,version,codec_id,can_write=2,'1.0.0',ID,True
    batch_read_api_version=1

    def __init__(self,cancellation=None):
        self.cancel=cancellation
        self.native=OxenfreeSceneChoiceLiterals()
        self.fmt=ChoiceDocument()
        self.graphics=OxenfreeLargeSceneArchive(cancellation)
        self.serialized=self.graphics.serialized

    def validate_config(self,config):
        config=dict(configuration(config))
        if set(config)!={'variant','group'} or config['variant']!=CONFIG['variant'] or config['group'] not in _GROUPS:
            raise GameAssetError('config','Select a pinned OXENFREE scene choice family')

    def validate_context(self,config,*,context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale!='en':
            raise GameAssetError('context','OXENFREE native scene fallback source is English')

    def raw(self,source,index,member):
        return self.serialized.read(source,index.state.data_offset+member.state.relative_offset,member.size)

    def scripts(self,source,rows,reference):
        idx=self.serialized.inspect(source,SERIAL_CONFIG)
        result={}
        for path,m in ((m.state.path_id,m) for m in idx.members if m.state.class_id==114 and m.state.path_id in rows):
            raw=self.raw(source,idx,m)
            if unpack_from('<iq',raw,16)!=reference:
                raise GameAssetError('variant','Pinned scene Script identity changed')
            normalized=raw[:16]+pack('<iq',1,826)+raw[28:]
            doc=self.native.parse(normalized,CHOICE_CONFIG)
            if {u.key for u in doc.units}!=set(rows[path]):
                raise GameAssetError('variant','Pinned scene choice keys changed')
            result[path]=(m.key,raw,doc)
        if set(result)!=set(rows):
            raise GameAssetError('variant','Pinned scene is missing a Script')
        return idx,result

    def open_bundle(self,stack,source,settings):
        scene,reference,anchor,structure,rows=settings
        bundle=FamilyBundle(scene,structure,self.cancel)
        outer=bundle.inspect(source)
        data=stack.enter_context(bundle.decoded(source,outer))
        reader=Reader(data,bundle)
        companion=NodeStream(reader,next(n for n in outer.state.nodes if n.name==bundle.scene+b'.sharedAssets'))
        objects=self.serialized.inspect(companion,SERIAL_CONFIG)
        witnesses=tuple(m for m in objects.members if m.state.path_id==reference and m.state.class_id==115)
        if len(witnesses)!=1 or sha256(self.raw(companion,objects,witnesses[0])).hexdigest()!=anchor:
            raise GameAssetError('variant','Pinned bundled MonoScript identity changed')
        native=NodeStream(reader,bundle.scene_node(outer.state))
        idx,scripts=self.scripts(native,rows,(1,reference))
        if b'archive:/'+bundle.scene+b'/'+bundle.scene+b'.sharedAssets\0' not in idx.state.metadata:
            raise GameAssetError('variant','Pinned bundled scene pointer dependency changed')
        return bundle,outer,data,native,idx,scripts,self.graphics.collect(data,outer,IMAGE_VARIANT)

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        group=config['group']
        specs,names=_GROUPS[group]
        if set(sources)!=set(specs):
            raise GameAssetError('sources','Expected the exact pinned OXENFREE scene family sources')
        values={}; pictures={}; members=[]; shadows={}
        for file,spec in specs.items():
            with ExitStack() as stack:
                if isinstance(spec,tuple):
                    _,_,_,_,idx,scripts,images=self.open_bundle(stack,sources[file],spec)
                    rows=spec[-1]
                    pictures[file]=images
                    prefix=file.rsplit('/',1)[1]
                    members.extend(ArchiveMember(prefix+'/'+m.key,prefix+'/'+m.name,m.size) for m in images.members)
                else:
                    idx,scripts=self.scripts(sources[file],spec,(1,826))
                    rows=spec
                for path,(_,body,doc) in scripts.items():
                    shadows[file,path]=sha256(body).digest()
                    for unit in doc.units:
                        key=rows[path][unit.key]
                        if values.setdefault(key,unit.source)!=unit.source:
                            raise GameAssetError('conflict','OXENFREE source choice aliases disagree')
        doc=encode([(f'choice-{i:04}',values[i]) for i in range(names)])
        return ArchiveIndex(ID,(ArchiveMember(DOC,DOC,len(doc)),*members),State(group,doc,shadows,pictures,context.target_locale))

    def read_member(self,sources,index,key,output,config,*,context):
        return self.read_members(sources,index,(key,),lambda _:nullcontext(output),config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        fresh=self.inspect(sources,config,context=context)
        if not same(index,fresh):raise GameAssetError('snapshot','OXENFREE scene family changed')
        if DOC in keys:
            with open_output(DOC) as sink:_write(sink,fresh.state.document)
        for file,images in fresh.state.images.items():
            prefix=file.rsplit('/',1)[1]+'/'
            selected=[k for k in keys if k.startswith(prefix)]
            if not selected:continue
            spec=_GROUPS[fresh.state.group][0][file]
            bundle=FamilyBundle(spec[0],spec[3],self.cancel)
            with bundle.decoded(sources[file],images.state.outer) as data:
                for key in selected:
                    view=images.member(key[len(prefix):]).state
                    with open_output(key) as sink:
                        _write(sink,view.prefix)
                        for chunk in bundle._blocks(data,view.pixel_start,view.layout.byte_count):_write(sink,chunk)

    def changes(self,rows,scripts,values):
        updates={}
        for pid,(member,raw,doc) in scripts.items():
            edits={u.key:values[rows[pid][u.key]] for u in doc.units if rows[pid][u.key] in values}
            if edits:
                body=self.native.render(doc,edits,CHOICE_CONFIG)
                updates[member]=BytesIO(body[:16]+raw[16:28]+body[28:])
        return updates

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        fresh=self.inspect(sources,config,context=context)
        if not same(index,fresh) or set(outputs)!=set(sources):
            raise GameAssetError('snapshot','OXENFREE scene family changed')
        edits=mapping(replacements)
        desired=fresh.state.document
        values={}
        if DOC in edits:
            item=edits.pop(DOC)
            if not 2<=_size(item)<=LIMIT:raise GameAssetError('limit','OXENFREE scene choices exceed their bound')
            desired=self.serialized.read(item,0,_size(item))
            before=self.fmt.parse(fresh.state.document,CONFIG)
            after=self.fmt.parse(desired,CONFIG)
            changed={b.key:b.source for a,b in zip(before.units,after.units,strict=True) if a.source!=b.source}
            if self.fmt.render(before,changed,CONFIG)!=desired:
                raise GameAssetError('metadata','OXENFREE choice projection changed outside text')
            values={int(k.removeprefix('choice-')):v for k,v in changed.items()}
        for key in edits:fresh.member(key)
        with ExitStack() as package:
            rebuilt={}
            for file,spec in _GROUPS[fresh.state.group][0].items():
                src=sources[file]
                result=src
                if isinstance(spec,tuple):
                    prefix=file.rsplit('/',1)[1]+'/'
                    image_edits={k[len(prefix):]:v for k,v in edits.items() if k.startswith(prefix)}
                    if values or image_edits:
                        with ExitStack() as stack:
                            bundle,outer,_,scene,idx,scripts,images=self.open_bundle(stack,src,spec)
                            native_edits=self.changes(spec[-1],scripts,values)
                            if image_edits:
                                result=package.enter_context(TemporaryFile('w+b'))
                                self.graphics.rebuild(src,images,image_edits,result,{'variant':IMAGE_VARIANT})
                                outer=bundle.inspect(result)
                            if native_edits:
                                scene_file=stack.enter_context(TemporaryFile('w+b'))
                                self.serialized.rebuild(scene,idx,native_edits,scene_file,SERIAL_CONFIG)
                                plan=bundle.append(result,outer,scene_file)
                                result=package.enter_context(TemporaryFile('w+b'))
                                for chunk in bundle._blocks(plan,0,_size(plan)):_write(result,chunk)
                elif values:
                    idx,scripts=self.scripts(src,spec,(1,826))
                    native_edits=self.changes(spec,scripts,values)
                    if native_edits:
                        result=package.enter_context(TemporaryFile('w+b'))
                        self.serialized.rebuild(src,idx,native_edits,result,SERIAL_CONFIG)
                rebuilt[file]=result
            checked=self.inspect(rebuilt,config,context=context)
            if checked.state.document!=desired or tuple((m.key,m.name) for m in checked.members)!=tuple(
                    (m.key,m.name) for m in fresh.members):
                raise GameAssetError('metadata','OXENFREE choice family failed its coupled reread')
            for file,body in rebuilt.items():
                for chunk in self.graphics.outer._blocks(body,0,_size(body)):_write(outputs[file],chunk)


from .oxenfree_choice_family_pins import GROUPS as _GROUPS
