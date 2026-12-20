"""Atomic English fallback choice and image package for one pinned scene.

SPDX-License-Identifier: GPL-3.0-only
"""
from contextlib import contextmanager
from dataclasses import dataclass, replace
from io import BytesIO
from struct import pack, unpack_from
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from .archive import MAX_BLOCK, _aliases, _size, _write
from .bundle_textures import NodeStream
from .circus_storage import HEADER, NODE, STORAGE, pack as encode_index
from .freeze import configuration, mapping
from .oxenfree_large import OxenfreeLargeSceneArchive, Reader, SERIAL_CONFIG, VARIANT as IMAGE_VARIANT
from .oxenfree_scene_choices import CONFIG as CHOICE_CONFIG, OxenfreeSceneChoiceLiterals
from .oxenfree_scene_storage import CONFIG as BUNDLE_CONFIG, MAX_EXPANDED, OxenfreeSceneBundle, UNITY, filters
from .projection import Projection
from .snapshot import same


ID = 'vn_unity_container:oxenfree-bombshelter-choice-image-pair'
CONFIG = {'variant':'oxenfree-unity6-bombshelter-choice-image-pair-v1'}
LOOSE = 'OXENFREE_Data/level20'
BUNDLE = 'OXENFREE_Data/StreamingAssets/AssetBundles/bombshelter'
SCENE = b'BuildPlayer-BombShelter'
SCRIPT = b'\x06\0\0\0Script\0\0\0\0\0\0\xd7\xb6\xca\xa5\xf8\x85\xb8\xe6\xdd\x59\x3f\xcf\x4c\x96\x91\xb5\x06\0\0\0Script\0\0\0\0\0\0\x0f\0\0\0Assembly-CSharp\0'
OBJECT = 'class-114/path-p1250.object'
CHOICE = '4526524:left'
MAX_SCENE = 16 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


class ChoiceBundle(OxenfreeSceneBundle):
    scene=SCENE
    structure=((SCENE+b'.sharedAssets',4),(SCENE,4),(SCENE+b'.resource',0))

    def inspect(self, source, config=BUNDLE_CONFIG):
        index = self._inspect(source, config, private_node_limit=MAX_EXPANDED)
        s = index.state
        player, at = self._string(source, 12)
        version, _ = self._string(source, at)
        if (s.format != 8 or s.flags != 0x243 or player != b'5.x.x' or version != UNITY.encode('ascii')
                or tuple((n.name, n.flags) for n in s.nodes) != self.structure
                or not s.blocks or s.blocks[0].flags != 0x41 or s.blocks[0].expanded <= 32*1024**2
                or s.blocks[0].stored < 6 or any(s.metadata[:16]) or any(s.header_padding) or any(s.data_padding)
                or any(b.flags != 0 or b.expanded > MAX_BLOCK for b in s.blocks[1:])
                or self.scene_node(s).size > MAX_SCENE):
            fail('variant','Expected the exact Bombshelter UnityFS scene, resources and append layout')
        filters(self._read(source,s.blocks[0].physical,5))
        node=self.scene_node(s)
        if len(s.blocks)>1 and (node.offset != s.blocks[0].expanded or node.size != sum(b.expanded for b in s.blocks[1:])):
            fail('variant','Bombshelter appended storage must hold only the rebuilt scene node')
        return index

    def scene_node(self,state):
        return next(n for n in state.nodes if n.name==self.scene)

    @contextmanager
    def decoded(self, source, index):
        with super().expanded(source, index) as first:
            blocks = index.state.blocks
            yield Projection([(first,0,blocks[0].expanded), *[(source,b.physical,b.stored) for b in blocks[1:]]])

    def append(self, source, index, rebuilt):
        s = index.state
        scene=self.scene_node(s)
        if len(s.blocks)!=1 or not scene.size <= _size(rebuilt) <= MAX_SCENE:
            fail('bounds','Bombshelter can append one bounded rebuilt native scene')
        base=s.blocks[0]
        size=_size(rebuilt)
        lengths=[min(MAX_BLOCK,size-offset) for offset in range(0,size,MAX_BLOCK)]
        nodes=[replace(n,offset=s.expanded,size=size) if n==scene else n for n in s.nodes]
        raw=bytes(16)+pack('>I',1+len(lengths))+STORAGE.pack(base.expanded,base.stored,base.flags)
        raw+=b''.join(STORAGE.pack(length,length,0) for length in lengths)+pack('>I',len(nodes))
        raw+=b''.join(NODE.pack(n.offset,n.size,n.flags)+n.name+b'\0' for n in nodes)
        encoded=encode_index(raw)
        header=bytearray(s.prefix)
        padding=bytes((-(len(header)+len(s.header_padding)+len(encoded)))%16)
        total=len(header)+len(s.header_padding)+len(encoded)+len(padding)+base.stored+size
        HEADER.pack_into(header,s.size_field,total,len(encoded),len(raw),s.flags)
        plan=Projection([(bytes(header),0,len(header)),(s.header_padding,0,len(s.header_padding)),
            (encoded,0,len(encoded)),(padding,0,len(padding)),(source,base.physical,base.stored),(rebuilt,0,size)])
        self.inspect(plan)
        return plan


@dataclass(frozen=True)
class State:
    bundle: ArchiveIndex
    image: ArchiveIndex
    loose: ArchiveIndex
    scene: ArchiveIndex
    choice: bytes
    locale: str


class OxenfreeBombshelterPair:
    api_version, version, codec_id, can_write = 2,'1.0.0',ID,True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.bundle=ChoiceBundle(cancellation)
        self.graphics=OxenfreeLargeSceneArchive(cancellation)
        self.serialized=self.graphics.serialized
        self.text=OxenfreeSceneChoiceLiterals()

    def validate_config(self, config):
        if dict(configuration(config)) != CONFIG:
            fail('config','Choose the exact Bombshelter scene pair')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale!='en':
            fail('context','Bombshelter native scene fallback source is English')

    def capture(self, source, index, member):
        return self.serialized.read(source,index.state.data_offset+member.state.relative_offset,member.size)

    def choice(self, source):
        index=self.serialized.inspect(source,SERIAL_CONFIG)
        choices=tuple(m for m in index.members if m.name==OBJECT)
        if len(choices)!=1:
            fail('variant','Bombshelter source is missing its qualified Script path')
        member=choices[0]
        return index,member,self.capture(source,index,member)

    @staticmethod
    def shadow(raw):
        if unpack_from('<iq',raw,16)!=(1,671):
            fail('variant','Bombshelter bundled Script pointer changed')
        return raw[:16]+pack('<iq',1,826)+raw[28:]

    def inspect_open(self, sources, context, expanded, outer):
        loose_index,loose_member,loose=self.choice(sources[LOOSE])
        reader=Reader(expanded,self.bundle)
        shared=NodeStream(reader,outer.state.nodes[0])
        scripts=self.serialized.inspect(shared,SERIAL_CONFIG)
        anchor=tuple(m for m in scripts.members if m.state.path_id==671 and m.state.class_id==115)
        if len(anchor)!=1 or self.capture(shared,scripts,anchor[0])!=SCRIPT:
            fail('variant','Bombshelter bundled MonoScript witness changed')
        scene=NodeStream(reader,outer.state.nodes[1])
        scene_index,_,bundled=self.choice(scene)
        if b'archive:/'+SCENE+b'/'+SCENE+b'.sharedAssets\0' not in scene_index.state.metadata:
            fail('variant','Bombshelter scene external Script carrier changed')
        a=self.text.parse(loose,CHOICE_CONFIG)
        b=self.text.parse(self.shadow(bundled),CHOICE_CONFIG)
        if a.units!=b.units or tuple(u.key for u in a.units)!=(CHOICE,):
            fail('metadata','Bombshelter authored scene aliases disagree')
        images=self.graphics.collect(expanded,outer,IMAGE_VARIANT)
        members=(ArchiveMember('choice','choice/'+OBJECT,loose_member.size),*images.members)
        return ArchiveIndex(ID,members,State(outer,images,loose_index,scene_index,loose,context.target_locale))

    @contextmanager
    def opened(self, sources, config, context):
        self.validate_context(config,context=context)
        if set(sources)!={LOOSE,BUNDLE} or _aliases(sources[LOOSE],sources[BUNDLE]):
            fail('sources','Expected the two independent pinned Bombshelter and level20 sources')
        outer=self.bundle.inspect(sources[BUNDLE])
        with self.bundle.decoded(sources[BUNDLE],outer) as expanded:
            yield self.inspect_open(sources,context,expanded,outer),expanded

    def inspect(self, sources, config, *, context):
        with self.opened(sources,config,context) as (index,_):
            return index

    def read_member(self, sources, index, key, output, config, *, context):
        from contextlib import nullcontext
        self.read_members(sources,index,(key,),lambda _:nullcontext(output),config,context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        with self.opened(sources,config,context) as (fresh,data):
            if not same(index,fresh):fail('snapshot','Bombshelter source changed since inspection')
            for key in keys:
                member=fresh.member(key)
                with open_output(key) as sink:
                    if any(_aliases(sink,v) for v in sources.values()):fail('streams','Use independent outputs')
                    if key=='choice':
                        _write(sink,fresh.state.choice)
                    else:
                        view=member.state
                        _write(sink,view.prefix)
                        for chunk in self.bundle._blocks(data,view.pixel_start,view.layout.byte_count):_write(sink,chunk)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        updates=mapping(replacements,52)
        streams=[*sources.values(),*updates.values(),*outputs.values()]
        if (set(outputs)!={LOOSE,BUNDLE} or any(_size(x) for x in outputs.values()) or
                any(_aliases(a,b) for p,a in enumerate(streams) for b in streams[p+1:])):
            fail('streams','Use independent inputs and empty Bombshelter outputs')
        with self.opened(sources,config,context) as (fresh,data):
            if not same(index,fresh):fail('snapshot','Bombshelter source changed since inspection')
            state=fresh.state
            outer=state.bundle
            if len(outer.state.blocks)!=1:
                fail('variant','Edits must be rebuilt from the original Bombshelter bundle')
            text_update=updates.pop('choice',None)
            changes={}
            if text_update is not None:
                proposed=self.serialized.read(text_update,0,_size(text_update))
                original=self.text.parse(state.choice,CHOICE_CONFIG)
                after=self.text.parse(proposed,CHOICE_CONFIG)
                try:
                    changes={CHOICE:after.units[0].source}
                    if self.text.render(original,changes,CHOICE_CONFIG)!=proposed:
                        fail('metadata','Bombshelter replacement changes a non-display field')
                except (FormatError, IndexError) as error:
                    raise GameAssetError('variant','Bombshelter replacement is outside the native choice view') from error
            for key in updates:fresh.member(key)
            with TemporaryFile('w+b') as image_output, TemporaryFile('w+b') as scene_output, TemporaryFile('w+b') as loose_output:
                if updates:
                    self.graphics.rebuild(sources[BUNDLE],state.image,updates,image_output,{'variant':IMAGE_VARIANT})
                    native_bundle=image_output
                    outer=self.bundle.inspect(image_output)
                else:
                    native_bundle=sources[BUNDLE]
                if changes:
                    scene=NodeStream(Reader(data,self.bundle),state.bundle.state.nodes[1])
                    scene_index, scene_member, bundled=self.choice(scene)
                    loose_index, loose_member, _=self.choice(sources[LOOSE])
                    source_doc=self.text.parse(self.shadow(bundled),CHOICE_CONFIG)
                    result=self.text.render(source_doc,changes,CHOICE_CONFIG)
                    exact=result[:16]+bundled[16:28]+result[28:]
                    self.serialized.rebuild(scene,scene_index,{scene_member.key:BytesIO(exact)},scene_output,SERIAL_CONFIG)
                    self.serialized.rebuild(sources[LOOSE],loose_index,{loose_member.key:text_update},loose_output,SERIAL_CONFIG)
                    final=self.bundle.append(native_bundle,outer,scene_output)
                    loose_native=loose_output
                else:
                    final=native_bundle
                    loose_native=sources[LOOSE]
                # The coupled choice, exact image identities and native transport
                # are reread before either result leaves the package's staging.
                rebuilt={LOOSE:loose_native,BUNDLE:final}
                confirmed=self.inspect(rebuilt,config,context=context)
                if tuple((m.key,m.name) for m in confirmed.members)!=tuple((m.key,m.name) for m in fresh.members):
                    fail('metadata','Bombshelter altered published native identities')
                if text_update is not None and proposed!=confirmed.state.choice:
                    fail('metadata','Bombshelter alias text was not committed to both views')
                for path, body in rebuilt.items():
                    for chunk in self.bundle._blocks(body,0,_size(body)):_write(outputs[path],chunk)
