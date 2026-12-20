# SPDX-License-Identifier: GPL-3.0-only
"""Exact loose Death Mark II player asset groups."""
from .death_mark_ii_assets import DeathMarkTextureWriter
from .texture import RawTextureCodec
from scriptneko.sdk import GameAssetError

PACKAGE = 'vn_unity_container:death-mark-ii-loose-textures'
IMAGE = 'vn_unity_container:death-mark-ii-loose-raw'
NAMES=frozenset('SpiritHunter3_Data/'+name for name in (
    'globalgamemanagers.assets','resources.assets','sharedassets0.assets','sharedassets2.assets'))


class DeathMarkLooseWriter(DeathMarkTextureWriter):
    codec_id = PACKAGE

    @classmethod
    def validate_config(cls, config):
        super().validate_config(config)
        name=config['asset_file']
        if name not in NAMES or tuple(config['resource_files']) not in ((),(name+'.resS',)):
            raise GameAssetError('variant','Pin the exact Death Mark II loose SerializedFile and resource')

    def inline_tail(self, source, offset, count):
        if count != 16:
            return super().inline_tail(source,offset,count)
        raw=self.serialized.read(source,offset,count)
        return raw if raw==bytes(16) else None


class DeathMarkLooseRaw(RawTextureCodec):
    codec_id = IMAGE

    def decode(self,raw,config):
        # Preserve the full native raw envelope in the public snapshot.
        from dataclasses import replace
        from .texture import describe
        self.validate_config(config)
        if type(raw) is not bytes:
            raise GameAssetError('variant','Loose native textures require immutable bytes')
        desc=describe(raw[:73728],config['unity_version'],len(raw))
        stop=desc.pixel_offset+desc.byte_count
        if raw[stop:]!=bytes(16):
            return super().decode(raw,config)
        cell=super().decode(raw[:stop],config)
        return replace(cell,raw=raw)

    def encode(self,document,replacements,config):
        from dataclasses import replace
        from .texture import describe
        self.validate_config(config)
        raw=document.raw
        desc=describe(raw[:73728],config['unity_version'],len(raw))
        stop=desc.pixel_offset+desc.byte_count
        if raw[stop:]!=bytes(16):
            return super().encode(document,replacements,config)
        return super().encode(replace(document,raw=raw[:stop]),replacements,config)+raw[stop:]
