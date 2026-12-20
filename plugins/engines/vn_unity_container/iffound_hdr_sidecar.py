# SPDX-License-Identifier: GPL-3.0-only
"""Capture a whole exact If Found generated-skybox reflection sidecar."""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import _aliases, _size, _write


ID = 'vn_unity_container:iffound-skybox-sidecar'
CONFIG = {'variant':'iffound-exact-bc6h-reflection-sidecar-v1'}
SIZE = 131232
SHA = '1875636ccd147ade47e8f1b9b6933750aefe749ce6e6ea00909f52eeeb988610'
KEY = 'skybox-cube'


class IfFoundSkyboxSidecar:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    @staticmethod
    def original(source, config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise GameAssetError('config','Choose the exact If Found reflection sidecar')
        if _size(source)!=SIZE:
            raise GameAssetError('variant','The reflection sidecar has a different extent')
        source.seek(0)
        body = source.read(SIZE)
        if len(body)!=SIZE or sha256(body).hexdigest()!=SHA:
            raise GameAssetError('source_fingerprint','The reflection sidecar differs from the witnessed original')
        return body

    def inspect(self,source,config):
        self.original(source,config)
        return ArchiveIndex(self.codec_id,(ArchiveMember(KEY,'skybox.bc6h',SIZE),),SHA)

    def read_member(self,source,index,key,output,config):
        if _aliases(source,output) or index!=self.inspect(source,config) or index.state!=SHA:
            raise GameAssetError('snapshot','The reflection sidecar handle or snapshot changed')
        index.member(key)
        _write(output,self.original(source,config))

    def rebuild(self,source,index,replacements,output,config):
        if replacements or _size(output) != 0:
            raise GameAssetError('conflict','Use a prepared skybox DDS in Create patch')
        self.read_member(source,index,KEY,output,config)
