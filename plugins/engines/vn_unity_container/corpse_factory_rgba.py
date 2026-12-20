# SPDX-License-Identifier: GPL-3.0-only
"""Exact Corpse Factory Unity2020.3.22 native BC mip-chain colour edits."""
from scriptneko.sdk import GameAssetError
from .texture import describe
from .somnium2_large import Somnium2LargeRaw
from .somnium2_rgba_image import Somnium2LosslessRgbaImage
from .rgba_promotion_package import RgbaPhysicalPackage

UNITY = '2020.3.22f1'


class CorpseFactoryLayout:
    @staticmethod
    def describe_texture(prefix, unity_version, size):
        if unity_version != UNITY:
            raise GameAssetError('variant', 'Select the reviewed Corpse Factory Unity2020.3.22 layout')
        return describe(prefix, unity_version, size, allow_blocks=True,
                        allow_bc7=True, allow_streaming_mipmaps=True)


class CorpseFactoryRaw(CorpseFactoryLayout, Somnium2LargeRaw):
    unity_version = UNITY
    variant = 'corpse-factory-reviewed-native-raw-views-v1'

    @staticmethod
    def validate_tail(tail):
        if tail and (len(tail) not in (16, 19) or any(tail)):
            raise GameAssetError('metadata', 'Unknown native inline texture suffix')


class CorpseFactoryRgbaImage(Somnium2LosslessRgbaImage):
    codec_id = 'vn_unity_container:corpse-factory-lossless-rgba32'
    unity_version = UNITY
    variant = 'corpse-factory-unity2020-lossless-bc-rgba32-v1'
    layout_type = CorpseFactoryLayout
    raw_type = CorpseFactoryRaw


class CorpseFactoryPhysical(CorpseFactoryLayout, RgbaPhysicalPackage):
    codec_id = 'vn_unity_container:private-corpse-factory-rgba-physical'
    unity_versions = (UNITY,)

    def inline_tail(self, source, offset, count):
        if count not in (0, 16, 19):
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail
