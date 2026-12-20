# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed Coffee2 native graphics closure; a local CRC remains enabled."""
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from tempfile import SpooledTemporaryFile
from threading import RLock
import json
from .somnium2_rgba_package import Somnium2RgbaPackage,frozen_config,frozen_mapping,identity
from .coffee2_rgba import Coffee2Bundle,Coffee2Physical
from .coffee2_catalog import Coffee2Catalog,MAX_CATALOG
from .archive import _size,_write
from .extended_bundle import VARIANT as BUNDLE
from scriptneko.sdk import GameAssetError

VARIANT='coffee2-native-game-graphics-local-crc-v1'
SCOPE_SHA256='bd129ee999cb3bfce16da8c5f3e3fd2d3dbf183fd85d8c8d5f80c35d1d6237fb'


def fail(code,message):raise GameAssetError(code,message)


class Coffee2GraphicsPackage(Somnium2RgbaPackage):
    codec_id='vn_unity_container:coffee2-native-game-graphics'

    def __init__(self,cancellation=None):
        self.cancellation=cancellation;raw=Path(__file__).with_name('coffee2_graphics_scope.json').read_bytes()
        if len(raw)>65536 or sha256(raw).hexdigest()!=SCOPE_SHA256:fail('config','Reviewed Coffee2 native scope metadata changed')
        scope=json.loads(raw);self.groups=tuple(scope['groups']);self.readonly=tuple(sorted(scope['readonly'].items()));self.catalog_name=scope['catalog_file'];self.catalog_template=scope['catalog_template'];self.crc_bundle=scope['crc_bundle'];self.expected_images=scope['images'];self.required=frozenset(n for g in self.groups for n in g['files'])|frozenset(n for n,_ in self.readonly)|{self.catalog_name};self.children=tuple(Coffee2Bundle(cancellation) if g['kind']=='bundle' else Coffee2Physical(cancellation) for g in self.groups);self.crc_group=next(i for i,g in enumerate(self.groups) if g['name']==self.crc_bundle);self._crc_proofs=set();self._crc_lock=RLock()
        if len(self.groups)!=31 or len(self.required)!=39:fail('config','Qualified Coffee2 native closure changed')

    @staticmethod
    def validate_config(config):
        if dict(frozen_config(config))!={'variant':VARIANT}:fail('config','Select the exact Coffee2 native local-CRC graphics package')

    def read_catalog(self,sources):
        source=sources[self.catalog_name];size=_size(source)
        if not 1<=size<=MAX_CATALOG:fail('catalog','Native Coffee2 catalogue exceeds its bound')
        parts=[]
        for offset in range(0,size,65536):
            self.check();source.seek(offset);raw=source.read(min(65536,size-offset))
            if type(raw) is not bytes or len(raw)!=min(65536,size-offset):fail('conflict','Native Coffee2 catalogue changed during capture')
            parts.append(raw)
        raw=b''.join(parts)
        if _size(source)!=size:fail('conflict','Native Coffee2 catalogue changed size')
        return raw,Coffee2Catalog(raw,self.catalog_template)

    def readonly_facts(self,sources):
        facts=super().readonly_facts(sources);raw,_=self.read_catalog(sources)
        # Catalogue is writable ONLY through its pinned append-only schema.
        # Snapshot the complete current bytes alongside the fixed dependencies.
        return facts+((self.catalog_name,len(raw),sha256(raw).digest()),)

    def validate_crc(self,sources,index):
        raw,catalog=self.read_catalog(sources);facts={n:(size,digest) for n,size,digest in index.state.readonly}
        if facts[self.catalog_name]!=(len(raw),sha256(raw).digest()):fail('conflict','Native Coffee2 catalogue changed after snapshot')
        child=self.children[self.crc_group];native=index.state.children[self.crc_group].state.bundle_index;state=native.state
        if catalog.size!=state.size:fail('catalog','Native Coffee2 bundle size differs from its local request option')
        key=(state.source_sha256,catalog.crc)
        with self._crc_lock:known=key in self._crc_proofs
        if not known:
            actual=child.bundle.virtual_crc32(sources[self.crc_bundle],native,{'variant':BUNDLE})
            if actual!=catalog.crc:fail('catalog','Native Coffee2 CRC does not match the complete decompressed bundle stream')
            with self._crc_lock:
                if len(self._crc_proofs)>=64:self._crc_proofs.clear()
                self._crc_proofs.add(key)

    def inspect(self,sources,config,*,context):
        sources=frozen_mapping(sources,39);result=super().inspect(sources,config,context=context)
        if len(result.members)!=self.expected_images:fail('variant','Coffee2 game-image inventory changed')
        self.validate_crc(sources,result);return result

    def checked(self,sources,index,config,context):
        fresh=super().checked(sources,index,config,context);self.validate_crc(sources,fresh);return fresh

    def rebuild(self,sources,index,replacements,outputs,config,*,context):
        sources=frozen_mapping(sources,39);outputs=frozen_mapping(outputs,39);replacements=frozen_mapping(replacements);config=frozen_config(config)
        if set(outputs)!=set(sources):fail('sources','Complete Coffee2 native output group required')
        source_ids={identity(s) for s in sources.values()};output_ids=[identity(s) for s in outputs.values()]
        if any(_size(s) for s in outputs.values()) or len(set(output_ids))!=len(output_ids) or source_ids.intersection(output_ids):fail('stream','Coffee2 native outputs must be empty and independent')
        fresh=self.checked(sources,index,config,context);old_raw,old_catalog=self.read_catalog(sources)
        with ExitStack() as owned:
            native=owned.enter_context(SpooledTemporaryFile(max_size=2*1024**2));catalog_sink=owned.enter_context(SpooledTemporaryFile(max_size=1024**2));delegated=dict(outputs);delegated[self.crc_bundle]=native;delegated[self.catalog_name]=catalog_sink
            # Changed CRC-bearing data must be readable for checksum validation;
            # caller outputs may be write-only SDK bounded writers.
            super().rebuild(sources,fresh,replacements,delegated,config,context=context)
            storage=self.children[self.crc_group].bundle;new_index=storage.inspect(native,{'variant':BUNDLE});new_size,new_sha=new_index.state.size,new_index.state.source_sha256;old_sha=fresh.state.children[self.crc_group].state.bundle_index.state.source_sha256
            if new_sha==old_sha:updated=old_raw
            else:
                crc=storage.virtual_crc32(native,new_index,{'variant':BUNDLE});updated=old_catalog.update(crc,new_size)
            # Hash submitted bytes against the just-verified native plan.
            self.copy_unchanged(native,outputs[self.crc_bundle],new_size,new_sha)
            for offset in range(0,len(updated),65536):self.check();_write(outputs[self.catalog_name],updated[offset:offset+65536])
        self.checked(sources,index,config,context)
