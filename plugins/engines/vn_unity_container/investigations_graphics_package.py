# SPDX-License-Identifier: GPL-3.0-only
"""Whole installed graphics group with maintained native catalogue CRC checks."""
from contextlib import ExitStack
from hashlib import sha256
import tempfile
from scriptneko.sdk import GameAssetError
from .archive import _size,_write
from .freeze import configuration,mapping
from .somnium2_rgba_package import Somnium2RgbaPackage,identity
from .investigations_storage import InvestigationsTextureBundle
from .investigations_catalog import Catalog,validate_settings,MAX_CATALOG
from .extended_bundle import VARIANT as BUNDLE
from .investigations_metadata import load as load_metadata

VARIANT='investigations-unity2022-reviewed-graphics-catalog-v1'
CATALOG='GK12_Data/StreamingAssets/aa/catalog.json'
SETTINGS='GK12_Data/StreamingAssets/aa/settings.json'
PLAYER='UnityPlayer.dll'


def fail(code,message):raise GameAssetError(code,message)


class InvestigationsGraphicsPackage(Somnium2RgbaPackage):
    codec_id='vn_unity_container:investigations-reviewed-graphics'
    expected_groups=76
    expected_files=79

    @classmethod
    def load_scope(cls):
        return load_metadata('investigations_rgba_scope.json')

    def __init__(self,cancellation=None):
        self.cancellation=cancellation;scope=self.load_scope()
        self.groups=tuple(scope['groups']);self.readonly=tuple(sorted(scope['readonly'].items()))
        self.required=frozenset(n for group in self.groups for n in group['files'])|frozenset(n for n,_ in self.readonly)|{CATALOG}
        if (len(self.groups)!=self.expected_groups or len(self.required)!=self.expected_files
                or {n for n,_ in self.readonly}!={SETTINGS,PLAYER}
                or any(g['kind']!='bundle' or g['files']!=[g['name']] for g in self.groups)):
            fail('config','Qualified Investigations graphics closure metadata changed')
        self.children=tuple(InvestigationsTextureBundle(cancellation) for _ in self.groups)
        self.catalog_names=tuple(g['name'].rsplit('/',1)[-1] for g in self.groups if g['name']!='GK12_Data/data.unity3d')
        self._catalog_cache=None

    @staticmethod
    def validate_config(config):
        try:safe=configuration(config)
        except ValueError as error:raise GameAssetError('config','Unstable Investigations graphics configuration') from error
        if dict(safe)!={'variant':VARIANT}:fail('config','Select the exact reviewed Investigations graphics/catalogue variant')

    def bytes(self,source,maximum):
        size=_size(source)
        if not 1<=size<=maximum:fail('limit','Native loader/catalogue exceeds its qualified byte bound')
        parts=[]
        for offset in range(0,size,65536):
            self.check();source.seek(offset);raw=source.read(min(65536,size-offset))
            if type(raw) is not bytes or len(raw)!=min(65536,size-offset):fail('stream','Native closure source changed during reading')
            parts.append(raw)
        if _size(source)!=size:fail('conflict','Native closure source changed size')
        return b''.join(parts)

    def catalog(self,sources):
        raw=self.bytes(sources[CATALOG],MAX_CATALOG)
        if self._catalog_cache is None or self._catalog_cache[0]!=raw:
            parsed=Catalog(raw);targets=parsed.targets(self.catalog_names);self._catalog_cache=(raw,parsed,targets)
        return self._catalog_cache

    def readonly_facts(self,sources):
        result=[]
        for name,expected in self.readonly:
            raw=self.bytes(sources[name],64*1024**2)
            if sha256(raw).hexdigest()!=expected:fail('loader','Exact reviewed UnityPlayer/settings fingerprint required')
            if name==SETTINGS:validate_settings(raw)
            result.append((name,len(raw),sha256(raw).digest()))
        raw,_parsed,_targets=self.catalog(sources)
        result.append((CATALOG,len(raw),sha256(raw).digest()))
        return tuple(result)

    def child_inspect(self,sources,ordinal,context):
        result=super().child_inspect(sources,ordinal,context);group=self.groups[ordinal]
        if len(result.members)!=group['images']:fail('variant','Native standard image count differs from the reviewed scope')
        if group['name']!='GK12_Data/data.unity3d':
            _raw,_parsed,targets=self.catalog(sources);target=targets[group['name'].rsplit('/',1)[-1]]
            source=sources[group['name']]
            if _size(source)!=target.size:fail('catalog','Native bundle size differs from its catalogue')
            if target.crc:
                actual=self.children[ordinal].bundle.virtual_crc32(source,result.state.bundle_index,{'variant':BUNDLE})
                if actual!=target.crc:fail('catalog','Native bundle CRC differs from its enabled catalogue check')
        return result

    def copy(self,source,output,size,expected):
        digest=sha256()
        for offset in range(0,size,65536):
            self.check();source.seek(offset);raw=source.read(min(65536,size-offset))
            if type(raw) is not bytes or len(raw)!=min(65536,size-offset):fail('stream','Native submitted source changed during copying')
            digest.update(raw);_write(output,raw)
        if digest.digest()!=expected or _size(source)!=size:fail('conflict','Native bytes submitted to output differ from their complete witness')

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        try:
            config=configuration(config);sources=mapping(sources,self.expected_files)
            outputs=mapping(outputs,self.expected_files);replacements=mapping(replacements)
        except ValueError as error:raise GameAssetError('mapping','Unstable native graphics/catalogue inputs') from error
        fresh=self.checked(sources,index,config,context)
        if set(outputs)!=set(sources):fail('sources','Exact complete native graphics/catalogue output group required')
        source_ids={identity(s) for s in sources.values()};sink_ids=[identity(s) for s in outputs.values()]
        if len(set(sink_ids))!=len(sink_ids) or source_ids.intersection(sink_ids) or any(_size(s) for s in outputs.values()):
            fail('stream','Every native output must be empty and independent')
        changes={}
        for key,stream in replacements.items():
            binding=fresh.member(key).state
            if identity(stream) in source_ids or identity(stream) in set(sink_ids):fail('stream','A graphics replacement aliases a native source/output')
            changes.setdefault(binding.group,{})[binding.key]=stream
        _raw,catalog,targets=self.catalog(sources);catalog_changes={};changed=[]
        with ExitStack() as owned:
            for ordinal,group in enumerate(self.groups):
                source=sources[group['name']];child=self.children[ordinal];child_index=fresh.state.children[ordinal]
                if ordinal not in changes:
                    witness=child_index.state.bundle_index.state
                    self.copy(source,outputs[group['name']],witness.size,witness.source_sha256)
                    continue
                stage=owned.enter_context(tempfile.SpooledTemporaryFile(max_size=2*1024**2))
                child.rebuild(source,child_index,changes[ordinal],stage,self.child_config(ordinal))
                native=child.bundle.inspect(stage,{'variant':BUNDLE});changed.append((group['name'],stage,native.state))
                if group['name']!='GK12_Data/data.unity3d':
                    name=group['name'].rsplit('/',1)[-1];target=targets[name]
                    crc=child.bundle.virtual_crc32(stage,native,{'variant':BUNDLE}) if target.crc else 0
                    if target.crc and not crc:fail('catalog','Changed data cannot disable an enabled native CRC check')
                    catalog_changes[name]=(crc,native.state.size)
            updated=catalog.update(catalog_changes)
            self.checked(sources,index,config,context)
            for name,stage,witness in changed:self.copy(stage,outputs[name],witness.size,witness.source_sha256)
            for name,size,digest in fresh.state.readonly:
                if name==CATALOG:
                    for offset in range(0,len(updated),65536):self.check();_write(outputs[name],updated[offset:offset+65536])
                else:self.copy(sources[name],outputs[name],size,digest)
            self.checked(sources,index,config,context)
