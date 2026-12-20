# SPDX-License-Identifier: GPL-3.0-only
"""Exact 2022.3.62f2 Rose2 Texture2D paths including empty inline StreamingInfo."""

from pathlib import PurePosixPath

from .coffee2_stream_package import Coffee2StreamPackage
from .corpse_factory_texture import CorpseFactoryBc1
from .naninovel_texture import NaninovelBlockTexture
from scriptneko.sdk import ArchiveIndex, GameAssetError

from .rose2_textures import UNITY, Rose2Layout


INLINE_ALPHA_IDS = frozenset((21,22,23,24,38,39))
POSITIVE = {'globalgamemanagers.assets':{3:12},
    'resources.assets':{27:1,28:10,29:10,30:10,31:10,36:25,38:12,39:10,40:12},
    'sharedassets0.assets':{21:1,22:1,23:1,24:1,25:4,26:4,27:4,28:4,37:1,38:1,39:1}}


class Rose2AllPackage(Rose2Layout,Coffee2StreamPackage):
    codec_id = 'vn_unity_container:rose2-all-exact-textures'
    unity_versions = (UNITY,)
    max_source = 272*1024**2
    max_group = 280*1024**2

    # Keep the observed zero uint64 offset, uint32 size and empty path length.
    def inline_tail(self,source,offset,count):
        if count!=16:
            return None
        suffix=self.serialized.read(source,offset,count)
        return suffix if suffix==bytes(16) else None

    def inspect(self,sources,config,*,context):
        asset=PurePosixPath(config['asset_file']).name
        expected=POSITIVE.get(asset)
        if not expected or tuple(config['resource_files'])!=(config['asset_file']+'.resS',):
            raise GameAssetError('variant','Select the exact Rose2 native asset and paired sidecar')
        native=super().inspect(sources,config,context=context)
        by_key={row.key:row.state.path_id for row in native.state.asset_index.members if row.state.class_id==28}
        known=tuple(row for row in native.members if by_key[row.key] in expected)
        if {by_key[row.key]:row.state.layout.native_format for row in known}!=expected:
            raise GameAssetError('variant','Rose2 format inventory changed or lost a qualified Texture2D')
        for row in known:
            layout=row.state.layout
            should_be_inline=asset=='sharedassets0.assets' and by_key[row.key] in INLINE_ALPHA_IDS
            if bool(layout.stream_path)==should_be_inline or (should_be_inline and (
                    (layout.width,layout.height,layout.mip_count)!=(4096,4096,1) or row.state.tail!=bytes(16))):
                raise GameAssetError('variant','Rose2 inline extent or streamed routing changed')
        return ArchiveIndex(self.codec_id,known,native.state)


class Rose2BC1(Rose2Layout,CorpseFactoryBc1):
    codec_id='vn_unity_container:rose2-bc1'
    variant='rose2-bc1-palette-v1'


class Rose2InlineAlpha(Rose2Layout,NaninovelBlockTexture):
    codec_id='vn_unity_container:rose2-inline-alpha8'
    variant='rose2-inline-alpha8-4096-empty-stream-v1'
    family='raw'

    def accepts_format(self,native_format):
        return native_format==1

    @staticmethod
    def validate_tail(tail):
        if tail!=bytes(16):
            raise GameAssetError('variant','Expected the verified empty Unity StreamingInfo')
