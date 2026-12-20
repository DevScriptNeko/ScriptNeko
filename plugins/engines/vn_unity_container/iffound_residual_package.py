# SPDX-License-Identifier: GPL-3.0-only
"""Compose residual scene text with the legacy exact English If Found package."""
from collections import defaultdict
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from itertools import groupby
import json
from pathlib import Path
from struct import pack,unpack_from
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex,ArchiveMember,FormatError,GameAssetError
from .archive import _aliases,_size,_write
from .freeze import configuration,mapping
from .iffound_actor_facts import CONFIG as SERIALIZED, character, localised
from .iffound_controlled import projection,split
from .iffound_native_actors import (
    SCRIPTS, VARIANT as LEGACY, LOCALIZED_VARIANT, IfFoundNativeActors, IfFoundNativeActorLocales,
)
from .serialized import Reader, SerializedArchiveCodec
from .iffound_fallback_say import CONFIG as SAY_CONFIG, IfFoundFallbackSay, read_native
from .iffound_fallback_ui import VARIANT as UI_VARIANT, IfFoundFallbackUi, native_fields

ID = 'vn_unity_container:iffound-native-en-residual'
VARIANT = 'iffound-native-en-residual-composition-v1'
LOCALIZED_RESIDUAL_ID = 'vn_unity_container:iffound-native-locales-with-residual'
LOCALIZED_RESIDUAL_VARIANT = 'iffound-native-locales-with-en-residual-v1'
SCOPE = 'iffound_residual_scope.json'
MAX_BODY = 1024**2
SCRIPT_IDS = {'Character':140,'EndGameGroup':461,'LocalisationText':884,'Say':909,
              'Text':376,'TextMeshPro':580,'TextMeshProUGUI':940}


def fail(code,message,location=''):
    raise GameAssetError(code,message,location)


def protected_hash(raw, fields):
    digest=sha256()
    cursor=0
    for start,stop in fields:
        digest.update(pack('<I',start-cursor))
        digest.update(raw[cursor:start])
        cursor=stop
    tail=raw[cursor:]
    digest.update(pack('<I',len(tail)))
    digest.update(tail)
    return digest.hexdigest()


@dataclass(frozen=True)
class Residual:
    source: str
    native_key: str
    kind: str
    payload: bytes
    native_hash: bytes


@dataclass(frozen=True)
class Snapshot:
    legacy: ArchiveIndex
    residual: tuple


class IfFoundResidualPackage:
    codec_id=ID
    version='1.0.0'
    api_version=2
    can_write=True
    batch_read_api_version=1
    legacy_type=IfFoundNativeActors
    legacy_variant=LEGACY
    variant=VARIANT

    def __init__(self,check=lambda:None):
        self.check=check
        self.base=self.legacy_type(check)
        self.serialized=SerializedArchiveCodec()
        self.say=IfFoundFallbackSay()
        self.ui=IfFoundFallbackUi()
        self.scope=json.loads(Path(__file__).with_name(SCOPE).read_bytes())
        if self.scope.get('app_id')!=1041920 or self.scope.get('fields')!=330:
            fail('config','Expected exact native If Found residual scope')

    def base_config(self,value):
        try:
            cfg=configuration(value)
        except ValueError as error:
            raise GameAssetError('config','Unstable If Found residual configuration') from error
        if set(cfg)!={'variant','groups','scene_files'} or cfg['variant']!=self.variant:
            fail('config','Select the exact native If Found residual variant')
        return {**cfg,'variant':self.legacy_variant}

    def validate_config(self,config):
        self.base.validate_config(self.base_config(config))

    def validate_context(self,config,*,context):
        self.base.validate_context(self.base_config(config),context=context)

    def object(self,stream,index,member):
        if not 0<member.size<=MAX_BODY:
            fail('limit','If Found residual object exceeds 1 MiB',member.name)
        return self.serialized.read(stream,index.state.data_offset+member.state.relative_offset,member.size)

    def verify_script(self,raw,kind):
        if len(raw)<28 or unpack_from('<iq',raw,16)!=(1,SCRIPT_IDS[kind]):
            fail('variant','If Found native residual script identity changed',kind)

    def verify_script_authority(self,sources):
        stream=sources[SCRIPTS]
        index=self.serialized.inspect(stream,SERIALIZED)
        seen=set()
        inverse={value:name for name,value in SCRIPT_IDS.items()}
        for member in index.members:
            path=member.state.path_id
            if member.state.class_id!=115 or path not in inverse:
                continue
            raw=self.object(stream,index,member)
            length,=unpack_from('<I',raw)
            if length>128 or raw[4:4+length]!=inverse[path].encode('utf-8'):
                fail('variant','If Found native MonoScript authority changed',member.name)
            seen.add(path)
        if seen!=set(inverse):
            fail('layout','If Found residual MonoScript authority is incomplete')

    @staticmethod
    def verify_source_script_reference(index,source):
        reader=Reader(index.state.prefix,0)
        reader.pos=max(member.state.size_field+8 for member in index.members)
        for _ in range(reader.count()):
            reader.take(4)
            reader.align()
            reader.take(8)
        if not reader.count():
            fail('layout','If Found residual source lacks its MonoScript reference',source)
        reader.zero_string()
        reader.take(20)
        reference=reader.zero_string().decode('utf-8').replace('\\','/').rsplit('/',1)[-1]
        if reference!=Path(SCRIPTS).name:
            fail('layout','If Found residual source points to another MonoScript file',source)

    def row(self,source,stream,index,objects,plan):
        path,kind,loca,actor,expected=plan
        member=objects.get(path)
        if member is None or member.state.class_id!=(102 if kind=='TextMesh' else 114):
            fail('variant','If Found residual native object identity changed',source)
        raw=self.object(stream,index,member)
        if kind!='TextMesh':
            self.verify_script(raw,kind)
        if loca is not None:
            link=objects.get(loca)
            if link is None or link.state.class_id!=114:
                fail('variant','If Found missing native LocalisationText pointer',source)
            record=self.object(stream,index,link)
            self.verify_script(record,'LocalisationText')
            if localised(record)!=((0,path),-1):
                fail('context','If Found fallback became a translated table route',source)
        if kind=='Say':
            if loca is None or actor is None:
                fail('layout','If Found fallback Say requires exact native link and actor',source)
            line=read_native(raw)
            if line.actor!=(0,actor) or actor not in objects:
                fail('context','If Found native speaker pointer changed',source)
            actor_raw=self.object(stream,index,objects[actor])
            self.verify_script(actor_raw,'Character')
            payload=projection(raw,{0:character(actor_raw)})
            self.say.parse(payload,SAY_CONFIG)
            fields=(line.field,)
        else:
            if actor is not None:
                fail('layout','If Found native UI records do not carry speakers',source)
            payload=raw
            doc=self.ui.parse(payload,{'variant':UI_VARIANT,'component':kind})
            if len(doc.units)!=1:
                fail('context','If Found authored residual UI field changed scope',source)
            fields=tuple((field.start,field.stop) for field in doc.state if field.key==doc.units[0].key)
        if protected_hash(raw,fields)!=expected:
            fail('layout','If Found metadata around residual text changed',source)
        return Residual(source,member.key,kind,payload,sha256(raw).digest())

    def snapshot(self,sources,config,context):
        legacy_cfg=self.base_config(config)
        sources=mapping(sources,100)
        legacy=self.base.inspect(sources,legacy_cfg,context=context)
        if context.source_locale != 'en':
            return ArchiveIndex(self.codec_id, legacy.members, Snapshot(legacy, ()))
        self.verify_script_authority(sources)
        before_files=dict(legacy.state.files)
        residual=[]
        members=list(legacy.members)
        for source,plans in sorted(self.scope['scenes'].items()):
            if source not in sources:
                fail('sources','Missing pinned native residual source',source)
            stream=sources[source]
            self.check()
            current=self.serialized.inspect(stream,SERIALIZED)
            objects={m.state.path_id:m for m in current.members}
            if len(objects)!=len(current.members):
                fail('layout','Native If Found residual path identity collision',source)
            if any(plan[1]!='TextMesh' or plan[2] is not None for plan in plans):
                self.verify_source_script_reference(current,source)
            for plan in plans:
                extra=self.row(source,stream,current,objects,plan)
                id,kind=plan[:2]
                suffix=f'{Path(source).name}/{id}.residual'
                name=f'dialogue/fungus/{suffix}' if kind=='Say' else f'dialogue/initial/{kind}/{suffix}'
                key=f'residual-{Path(source).name}-{id}'
                members.append(ArchiveMember(key,name,len(extra.payload),extra))
                residual.append((key,extra))
            if self.base.writer.witness(stream)!=before_files[source]:
                fail('conflict','Native If Found residual inputs changed',source)
        if len(residual)!=330:
            fail('layout','If Found residual scope differs from reviewed records')
        return ArchiveIndex(self.codec_id,tuple(members),Snapshot(legacy,tuple(residual)))

    def checked(self,sources,index,config,context):
        fresh=self.snapshot(sources,config,context)
        if type(index) is not ArchiveIndex or index!=fresh or index.state!=fresh.state:
            fail('conflict','Native If Found residual snapshot changed')
        return fresh

    def inspect(self,sources,config,*,context):
        return self.snapshot(sources,config,context)

    def read_member(self,sources,index,key,output,config,*,context):
        @contextmanager
        def destination(_):
            yield output
        self.read_members(sources,index,(key,),destination,config,context=context)

    def read_members(self,sources,index,keys,open_output,config,*,context):
        sources=mapping(sources,100)
        fresh=self.checked(sources,index,config,context)
        if (type(keys) is not tuple or len(set(keys))!=len(keys) or not callable(open_output)
                or any(type(key) is not str for key in keys) or len(keys)>len(fresh.members)):
            fail('key','Expected a distinct, bounded native If Found member batch')
        residual=dict(fresh.state.residual)
        for extra,group in groupby(keys,key=lambda k:k in residual):
            if not extra:
                self.base.read_members(sources,fresh.state.legacy,tuple(group),open_output,
                                       self.base_config(config),context=context)
                continue
            for key in group:
                self.check()
                with open_output(key) as stream:
                    if any(_aliases(stream,source) for source in sources.values()):
                        fail('stream','If Found residual destination aliases original')
                    _write(stream,residual[key].payload)
        self.checked(sources,index,config,context)


    def replacement(self,wanted,before):
        adapter,cfg=(self.say,SAY_CONFIG) if before.kind=='Say' else (
            self.ui,{'variant':UI_VARIANT,'component':before.kind})
        try:
            originals=adapter.parse(before.payload,cfg)
            updated=adapter.parse(wanted,cfg)
            edits={old.key:new.source for old,new in zip(originals.units,updated.units,strict=True) if old.source!=new.source}
            if adapter.render(originals,edits,cfg)!=wanted:
                fail('layout','If Found replacement changed protected native text fields',before.source)
        except (FormatError,ValueError) as error:
            if isinstance(error,GameAssetError):
                raise
            raise GameAssetError('layout','If Found residual replacement diverges from its native writer',before.source) from error
        return split(wanted)[0] if before.kind=='Say' else wanted

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        sources,outputs,replacements=(mapping(sources,100),mapping(outputs,100),mapping(replacements))
        fresh=self.checked(sources,index,config,context)
        if set(outputs)!=set(sources) or len(replacements)>len(fresh.members):
            fail('sources','If Found residual export requires every original source')
        destination_values=tuple(outputs.values())
        if any(_aliases(out,source) for out in destination_values for source in sources.values()) or any(
                _aliases(first,second) for i,first in enumerate(destination_values) for second in destination_values[i+1:]):
            fail('stream','If Found residual output streams must be independent')
        if any(_size(output) for output in destination_values):
            fail('stream','If Found residual outputs must be empty')
        legacy,changes={},defaultdict(dict)
        extra=dict(fresh.state.residual)
        for key,stream in replacements.items():
            if key not in extra:
                legacy[key]=stream
                continue
            if any(_aliases(stream,s) for s in (*sources.values(),*outputs.values())):
                fail('stream','If Found residual replacement aliases an original or output')
            size=_size(stream)
            if not 0<size<=MAX_BODY*2:
                fail('limit','If Found residual replacement exceeds bounded size')
            after=self.serialized.read(stream,0,size)
            before=extra[key]
            native=self.replacement(after,before)
            if after!=before.payload:
                changes[before.source][before.native_key]=(native,before.native_hash)
        legacy_cfg=self.base_config(config)
        if not changes:
            self.base.rebuild(sources,fresh.state.legacy,legacy,outputs,legacy_cfg,context=context)
            return
        with ExitStack() as owned:
            interim={name:owned.enter_context(TemporaryFile()) if name in changes else stream
                     for name,stream in outputs.items()}
            self.base.rebuild(sources,fresh.state.legacy,legacy,interim,legacy_cfg,context=context)
            for name,updates in changes.items():
                stream=interim[name]
                self.check()
                current=self.serialized.inspect(stream,SERIALIZED)
                frozen={}
                for key,(raw,expected) in updates.items():
                    if sha256(self.object(stream,current,current.member(key))).digest()!=expected:
                        fail('layout','Base export changed the same residual native object',name)
                    frozen[key]=BytesIO(raw)
                self.serialized.rebuild(stream,current,frozen,outputs[name],SERIALIZED)
        self.checked(sources,index,config,context)


class IfFoundLocalizedResidualPackage(IfFoundResidualPackage):
    codec_id = LOCALIZED_RESIDUAL_ID
    variant = LOCALIZED_RESIDUAL_VARIANT
    legacy_type = IfFoundNativeActorLocales
    legacy_variant = LOCALIZED_VARIANT
