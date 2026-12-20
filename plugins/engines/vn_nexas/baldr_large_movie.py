# SPDX-License-Identifier: GPL-3.0-only
"""An exact MPEG source witness with no addressable ArchiveMember."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import ArchiveIndex,GameAssetError


ID='vn_nexas:baldr-large-mpeg-baseline'
VERSION='1.0.0'
VARIANT='baldr-mpeg1-opaque-source-v1'
LIMIT=512*1024**2
CHUNK=1024**2
HASH=re.compile('[0-9a-f]{64}')


@dataclass(frozen=True)
class Baseline:
    size:int
    digest:str


class BaldrLargeMovieBaseline:
    api_version=1
    codec_id=ID
    version=VERSION
    can_write=True

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','bytes','sha256'} or
                config['variant']!=VARIANT or type(config['bytes']) is not int or not 0<config['bytes']<=LIMIT or
                type(config['sha256']) is not str or not HASH.fullmatch(config['sha256'])):
            raise GameAssetError('variant','Select an exact bounded Baldr MPEG edition baseline')

    def inspect(self,source,config):
        self.validate_config(config)
        source.seek(0,2)
        if source.tell()!=config['bytes']:
            raise GameAssetError('variant','Baldr movie baseline file length changed')
        source.seek(0)
        if source.read(4)!=b'\x00\x00\x01\xba':
            raise GameAssetError('variant','Expected a pinned Baldr MPEG-1 Program Stream')
        source.seek(-4,2)
        if source.read(4)!=b'\x00\x00\x01\xb9':
            raise GameAssetError('variant','Expected the original Baldr MPEG program end packet')
        state=Baseline(config['bytes'],config['sha256'])
        self._transfer(source,state,None)
        return ArchiveIndex(ID,(),state)

    def read_member(self,source,index,member_key,output,config):
        raise GameAssetError('unknown_member','This captured opaque native movie exposes no editable members')

    def rebuild(self,source,index,replacements,output,config):
        self.validate_config(config)
        expected=Baseline(config['bytes'],config['sha256'])
        if (type(index) is not ArchiveIndex or index.codec_id!=ID or index.members or
                type(index.state) is not Baseline or index.state!=expected or
                not isinstance(replacements,Mapping) or replacements or source is output):
            raise GameAssetError('contract','Baldr movie baseline permits only exact no-op streaming export')
        self._transfer(source,expected,output)

    @staticmethod
    def _transfer(source,state,output):
        source.seek(0)
        fingerprint=sha256()
        left=state.size
        while left:
            limit=min(left,CHUNK)
            material=source.read(limit)
            if not material or len(material)>limit:
                raise GameAssetError('source_changed','Baldr movie baseline ended unexpectedly')
            fingerprint.update(material)
            if output is not None and output.write(material)!=len(material):
                raise GameAssetError('output_changed','Baldr movie baseline copy was truncated')
            left-=len(material)
        if source.read(1) or fingerprint.hexdigest()!=state.digest:
            raise GameAssetError('source_changed','Captured Baldr movie bytes changed')
