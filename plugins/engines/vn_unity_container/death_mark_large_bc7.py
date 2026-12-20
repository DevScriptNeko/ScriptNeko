# SPDX-License-Identifier: GPL-3.0-only
"""Exact Death Mark II SpriteAtlas parent format within a separate recipe."""
from scriptneko.sdk import GameAssetError

from .death_mark_ii_assets import DeathMarkTextureArchive, DeathMarkTextureProjection, DeathMarkTextureWriter, DeathMarkBc7, UNITY
from .texture import describe
from . import bc7

SHAPES = {(7224,8192),(5820,7700)}
IMAGE = 'vn_unity_container:death-mark-ii-atlas-bc7'
IMAGE_VARIANT = 'death-mark-ii-large-fixed-bc7-tiles-v1'
ARCHIVE = 'vn_unity_container:death-mark-ii-atlas-archive'
ARCHIVE_VARIANT = 'death-mark-ii-large-atlas-unityfs-v1'


class AtlasLayout:
    @staticmethod
    def describe_texture(prefix, unity_version, size):
        if unity_version!=UNITY:
            raise GameAssetError('variant','Select the exact Death Mark II SpriteAtlas engine version')
        layout=describe(prefix,unity_version,size,allow_bc7=True,allow_streaming_mipmaps=True)
        if (layout.width,layout.height) not in SHAPES or layout.native_format!=25 or layout.mip_count!=1:
            raise GameAssetError('variant','Select an exact admitted Death Mark II large BC7 atlas')
        return layout


class ArchiveProjection(AtlasLayout, DeathMarkTextureProjection):
    pass


class ArchiveWriter(AtlasLayout, DeathMarkTextureWriter):
    pass


class LargeAtlasArchive(DeathMarkTextureArchive):
    codec_id = ARCHIVE
    variant = ARCHIVE_VARIANT
    projection_type = ArchiveProjection
    writer_type = ArchiveWriter


class LargeAtlasBC7(AtlasLayout, DeathMarkBc7):
    codec_id = IMAGE
    variant = IMAGE_VARIANT

    def encode_pixels(self, original, width, height, pixels, native_format):
        if width % 4 or height % 4:
            raise GameAssetError('geometry','Large atlas requires a complete block grid')
        # Compare native tile bands before passing the small changed rectangles
        # to the exact BC7 encoder. Unedited compressed blocks are byte-stable.
        stride = width*4
        output=bytearray(original)
        for y in range(0,height,1024):
            self.check()
            rows=min(1024,height-y)
            begin=y*width
            end=(y+rows)*width
            native=original[begin:end]
            target=pixels[y*stride:(y+rows)*stride]
            if bc7.decode(native,width,rows)!=target:
                output[begin:end]=bc7.encode(native,width,rows,target,self.check)
        return bytes(output)
