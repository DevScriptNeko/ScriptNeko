# SPDX-License-Identifier: GPL-3.0-only
"""Bind a WILL caption original original without exposing one oversized editable member."""

from collections.abc import Mapping
from hashlib import sha256
import re

from scriptneko.sdk import ArchiveIndex, GameAssetError


ID='vn_unity_container:will-caption-original'
VARIANT='will-exact-extended-mdat-v1'
LIMIT=384*1024**2
BLOCK=1024**2


class WillCaptionOriginal:
    api_version=1
    version='1.0.0'
    codec_id=ID
    can_write=True

    def __init__(self, check=None):
        self.check=check or (lambda: None)

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','size','sha256'} or config['variant']!=VARIANT
                or type(config['size']) is not int or not 0<config['size']<=LIMIT
                or not isinstance(config['sha256'],str) or not re.fullmatch('[0-9a-f]{64}',config['sha256'])):
            raise GameAssetError('config','Select an exact local WILL AVC ending')

    def inspect(self, source, config):
        self.validate_config(config)
        source.seek(0)
        if source.read(8)[4:]!=b'ftyp':
            raise GameAssetError('variant','Expected a captured WILL AVC program stream')
        state=(config['size'],config['sha256'])
        self.transfer(source,state)
        return ArchiveIndex(ID,(),state)

    def read_member(self, source, index, member_key, output, config):
        raise GameAssetError('unknown_member','The captured WILL AVC original has no editable SDK members')

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        state=(config['size'],config['sha256'])
        if (type(index) is not ArchiveIndex or index.codec_id!=ID or index.members
                or index.state!=state or not isinstance(replacements,Mapping) or replacements or source is output):
            raise GameAssetError('contract','A captured WILL caption original supports only exact native copy')
        self.transfer(source,state,output)

    def transfer(self, source, state, output=None):
        remaining,expected=state
        fingerprint=sha256()
        source.seek(0)
        while remaining:
            self.check()
            limit=min(BLOCK,remaining)
            block=source.read(limit)
            if not 0<len(block)<=limit:
                raise GameAssetError('source_changed','Captured WILL caption original ended early')
            if output is not None and output.write(block)!=len(block):
                raise GameAssetError('output_changed','Captured WILL caption original copy was truncated')
            fingerprint.update(block)
            remaining-=len(block)
        if source.read(1) or fingerprint.hexdigest()!=expected:
            raise GameAssetError('source_changed','Captured WILL caption original stock fingerprint changed')
