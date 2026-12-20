# SPDX-License-Identifier: GPL-3.0-only
"""Combine WEE3's vetted native text, ordinary textures and exact Crunch textures."""
from collections.abc import Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath
from struct import pack_into

from .archive import _aliases, _size, _write
from .coffee2_stream_package import WeeNativePackage
from .crunch_image import NativeCrunchImage, VARIANT as CRUNCH
from .freeze import configuration, mapping
from .snapshot import same
from .texture_package import VARIANT as BASE
from .wee_hd_graphics import WeeLayout, WeeTextureStreams
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .wee3_fixed_palette_graphics import UNITY
from .serialized import Reader
from .texture import string


CODEC = 'vn_unity_container:wee3-hd-fixed-palette-and-xml'
VARIANT = 'wee3-hd-2018-fixed-palette-native-v1'
PATHS = {'resources.assets': frozenset((330,)), 'sharedassets0.assets': frozenset((77,124)),
         'globalgamemanagers.assets': frozenset()}
MAX_CRUNCH = 1024**2


def descriptor(raw, resource):
    reader = Reader(raw,0)
    string(reader)
    reader.take(4)
    reader.boolean()
    reader.align()
    width,height=(reader.number('i') for _ in range(2))
    complete_at=reader.pos
    complete,fmt,mips=(reader.number('i') for _ in range(3))
    reader.boolean()
    reader.boolean()
    reader.align()
    reader.take(4)
    pages,dimension=(reader.number('i') for _ in range(2))
    reader.take(32)
    assert reader.number('i')==0
    stream_at=reader.pos
    offset,size=(reader.number('I') for _ in range(2))
    sidecar=string(reader,4096)
    assert (width,height,fmt,mips,pages,dimension)==(2560,1440,29,1,1,2)
    assert complete==size and sidecar==resource and not any(raw[reader.pos:])
    return complete_at,stream_at,offset,size


def fail(code, message):
    raise GameAssetError(code, message)


class FixedStreams(WeeLayout, WeeNativePackage):
    unity_version = UNITY
    unity_versions = (UNITY,)
    allow_bc7 = False
    inline_tail = WeeTextureStreams.inline_tail


@dataclass(frozen=True)
class CrunchMember:
    key: str
    source: str
    offset: int
    count: int
    original: bytes
    complete_field: int
    stream_field: int


@dataclass(frozen=True)
class State:
    base: ArchiveIndex
    crunch_keys: tuple


class Wee3FixedPaletteArchive:
    api_version = 2
    batch_read_api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True

    def __init__(self,cancellation=None):
        self.base = FixedStreams(cancellation)
        self.serialization = self.base.serialized
        self.images = NativeCrunchImage(cancellation)

    @staticmethod
    def base_config(config, context=None):
        try:
            cfg = configuration(config)
        except ValueError as exc:
            raise GameAssetError('config','Invalid WEE3 immutable configuration') from exc
        required = {'variant','unity_version','asset_file','resource_files'}
        if (not isinstance(cfg,Mapping) or cfg.get('variant')!=VARIANT or cfg.get('unity_version')!=UNITY
                or set(cfg) not in (required|{'text_members'},required|{'locale_members'},
                                       required|{'locale_members','shared_startup_text'})):
            fail('config','Select the exact WEE3 HD textures and XML variant')
        root = PurePosixPath('WEE3 HD/WEE3_Data')
        if type(cfg['asset_file']) is not str:
            fail('config','WEE3 native asset source must be a string')
        asset = PurePosixPath(cfg['asset_file'])
        if asset.parent != root or asset.name not in PATHS or cfg['resource_files'] != (str(asset)+'.resS',):
            fail('config','Exact physical WEE3 HD carriers are required')
        base = dict(cfg)|{'variant':BASE}
        startup=base.pop('shared_startup_text',())
        if 'shared_startup_text' in cfg and (asset.name!='resources.assets' or startup!=('class-49/path-p808.textasset',)):
            fail('config','Expected the exact scoped common WEE3 startup TextAsset')
        if 'locale_members' in base:
            routes=base.pop('locale_members')
            if not isinstance(routes,Mapping) or set(routes)!={'en','ja','fr'}:
                fail('config','Exact WEE3 source locales are required')
            if (any(type(rows) is not tuple or any(type(name) is not str for name in rows)
                           or tuple(sorted(set(rows)))!=rows for rows in routes.values())
                    or sum(map(len,routes.values()))!=len(set().union(*routes.values()))):
                fail('config','WEE3 source locales must name disjoint sorted native objects')
            for rows in routes.values():
                FixedStreams.validate_config(base|{'text_members':rows})
            if context is not None and context.source_locale not in routes:
                fail('source_locale','Select English, Japanese or French for WEE3 HD')
            if any(set(startup).intersection(group) for group in routes.values()):
                fail('config','Native WEE3 startup text must be distinct from localized XML')
            base['text_members']=tuple(sorted(routes['en' if context is None else context.source_locale]+startup))
        FixedStreams.validate_config(base)
        return base, PATHS[asset.name]

    @classmethod
    def validate_config(cls, config):
        cls.base_config(config)

    def validate_context(self,config,*,context):
        from scriptneko.sdk import NativePackageContext
        if type(context) is not NativePackageContext:
            fail('context','Expected WEE3 native project locale context')
        base, _ = self.base_config(config,context)
        self.base.validate_context(base,context=context)

    def inspect(self,sources,config,*,context):
        self.validate_context(config,context=context)
        config, path_ids = self.base_config(config,context)
        try:
            sources = mapping(sources,17)
        except ValueError as exc:
            raise GameAssetError('sources','Unable to capture WEE3 physical sources') from exc
        base = self.base.inspect(sources,config,context=context)
        new = []
        asset = sources[config['asset_file']]
        resource, = config['resource_files']
        for item in base.state.asset_index.members:
            if item.state.path_id not in path_ids:
                continue
            if item.state.class_id != 28:
                fail('variant','Expected exact WEE3 Crunch Texture2D member')
            raw = self.serialization.read(asset,base.state.asset_index.state.data_offset+item.state.relative_offset,item.size)
            try:
                complete, stream, offset, count = descriptor(raw,PurePosixPath(resource).name)
            except (AssertionError,GameAssetError) as exc:
                raise GameAssetError('variant','Native WEE3 Crunch layout differs from the installed edition') from exc
            if not 0<count<=MAX_CRUNCH or offset+count>_size(sources[resource]):
                fail('bounds','Native WEE3 Crunch extent exceeds its reviewed source')
            name = item.name.removesuffix('.texture2d')+'.crunch.texture2d'
            state = CrunchMember(item.key,resource,offset,count,raw,complete,stream)
            new.append(ArchiveMember(item.key,name,count,state))
        if len(new)!=len(path_ids):
            fail('sources','Expected native WEE3 Crunch objects are missing')
        return ArchiveIndex(CODEC,base.members+tuple(new),State(base,tuple(member.key for member in new)))

    def checked(self,sources,index,config,context):
        fresh = self.inspect(sources,config,context=context)
        if not same(index,fresh) or any(index._members_by_key.get(item.key) is not item for item in index.members):
            fail('conflict','Native WEE3 source index changed')
        return fresh

    def read_member(self,sources,index,key,output,config,*,context):
        self.read_members(sources,index,(key,),lambda _:nullcontext(output),config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        try:
            sources = mapping(sources,17)
        except ValueError as exc:
            raise GameAssetError('sources','Unable to capture WEE3 read sources') from exc
        fresh = self.checked(sources,index,config,context)
        if (type(keys) is not tuple or len(keys)>len(fresh.members)
                or any(type(key) is not str for key in keys) or len(set(keys))!=len(keys)
                or not callable(open_output)):
            fail('contract','Expected bounded WEE3 member keys and output factory')
        for key in keys:
            member=fresh.member(key)
            with open_output(key) as sink:
                if any(_aliases(sink,src) for src in sources.values()):
                    fail('stream','WEE3 read output aliases a native source')
                record=member.state
                if type(record) is CrunchMember:
                    for chunk in self.serialization.blocks(sources[record.source],record.offset,record.count):
                        _write(sink,chunk)
                else:
                    self.base.project(sources,member,sink)
        self.checked(sources,index,config,context)

    def crunch_changes(self,sources,fresh,requests,sinks):
        changes={}
        for key,incoming in requests.items():
            record=fresh.member(key).state
            size=_size(incoming)
            if not 0<size<=MAX_CRUNCH or any(_aliases(incoming,stream) for stream in (*sources.values(),*sinks)):
                fail('texture','WEE3 Crunch replacement input is not independent and bounded')
            new=self.serialization.read(incoming,0,size)
            if self.serialization.read(incoming,0,size)!=new or _size(incoming)!=size:
                fail('conflict','WEE3 Crunch input changed during capture')
            prior=self.serialization.read(sources[record.source],record.offset,record.count)
            if prior==new:
                continue
            opts={'variant':CRUNCH}
            baseline=self.images.decode(prior,opts)
            candidate=self.images.decode(new,opts)
            keys=lambda doc:tuple((frame.frame_id,frame.width,frame.height) for frame in doc.frames)
            if keys(candidate)!=keys(baseline):
                fail('geometry','WEE3 Crunch replacement changed original frames')
            wanted={after.frame_id:after.png for before,after in zip(baseline.frames,candidate.frames,strict=True)
                    if before.png!=after.png}
            if not wanted or self.images.encode(baseline,wanted,opts)!=new:
                fail('texture','WEE3 Crunch replacement is not the original-based exact palette encoding')
            changes[key]=(record,new)
        return changes

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        try:
            sources,outputs,replacements=mapping(sources,17),mapping(outputs,17),mapping(replacements)
        except ValueError as exc:
            raise GameAssetError('sources','Unable to capture WEE3 native output maps') from exc
        fresh=self.checked(sources,index,config,context)
        if set(sources)!=set(outputs):
            fail('sources','WEE3 rebuild requires every physical output')
        sinks=tuple(outputs.values())
        if (any(_size(sink) or sink.tell() for sink in sinks)
                or any(_aliases(sink,src) for sink in sinks for src in sources.values())
                or any(_aliases(a,b) for offset,a in enumerate(sinks) for b in sinks[offset+1:])):
            fail('stream','WEE3 output files must be empty and distinct')
        ordinary,crunch={},{}
        for key,value in replacements.items():
            fresh.member(key)
            if any(_aliases(value,stream) for stream in (*sources.values(),*sinks)):
                fail('stream','WEE3 replacements must differ from every input and output')
            (crunch if key in fresh.state.crunch_keys else ordinary)[key]=value
        changes=self.crunch_changes(sources,fresh,crunch,sinks)
        base,_=self.base_config(config,context)
        if not changes:
            self.base.rebuild(sources,fresh.state.base,ordinary,outputs,base,context=context)
            return
        asset=base['asset_file']
        intermediate=BytesIO()
        self.base.rebuild(sources,fresh.state.base,ordinary,dict(outputs)|{asset:intermediate},base,context=context)
        parsed=self.serialization.inspect(intermediate,self.base.serialized_config(base))
        substitutions={}
        for key,(record,new) in changes.items():
            old=parsed.member(key)
            current=self.serialization.read(intermediate,parsed.state.data_offset+old.state.relative_offset,old.size)
            if old.state.class_id!=28 or current!=record.original:
                fail('conflict','Ordinary WEE3 writer changed the Crunch descriptor')
            resource=outputs[record.source]
            end=_size(resource)
            padding=(-end)%4
            if end+padding+len(new)>0xffffffff:
                fail('limit','WEE3 appended Crunch stream exceeds its 32-bit bound')
            resource.seek(end)
            _write(resource,bytes(padding))
            _write(resource,new)
            header=bytearray(current)
            pack_into('<I',header,record.complete_field,len(new))
            pack_into('<II',header,record.stream_field,end+padding,len(new))
            substitutions[key]=BytesIO(header)
        self.serialization.rebuild(intermediate,parsed,substitutions,outputs[asset],self.base.serialized_config(base))
        self.checked(sources,index,config,context)
