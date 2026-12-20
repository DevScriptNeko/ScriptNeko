"""Exact untransformed UnityFS offset wrappers for The Seven Mysteries of Honjo.

SPDX-License-Identifier: GPL-3.0-only
"""
from plugins.vn_unity_container.offset_archive import OffsetArchive

from plugins.vn_unity_container.coffee2_stream_package import Coffee2StreamPackage
from plugins.vn_unity_container.corpse_factory_texture import CorpseFactoryBc1, CorpseFactoryBc3, CorpseFactoryBc7, CorpseFactoryTextureLayout
from plugins.vn_unity_container.seabed_texture_archive import SeaBedTextureArchive
from plugins.vn_unity_container.texture_package import SerializedTexturePackageCodec


UNITY = '2021.3.8f1'


class HonjoTextureLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class HonjoBc1(HonjoTextureLayout, CorpseFactoryBc1):
    codec_id = 'vn_paranormasight_stream:honjo-bc1'
    variant = 'honjo-unity2021-bc1-palette-v1'


class HonjoBc3(HonjoTextureLayout, CorpseFactoryBc3):
    codec_id = 'vn_paranormasight_stream:honjo-bc3'
    variant = 'honjo-unity2021-bc3-palette-v1'


class HonjoBc7(HonjoTextureLayout, CorpseFactoryBc7):
    codec_id = 'vn_paranormasight_stream:honjo-bc7'
    variant = 'honjo-unity2021-bc7-exact-v1'


class HonjoTextureProjection(HonjoTextureLayout, SerializedTexturePackageCodec):
    pass


class HonjoTextureWriter(HonjoTextureLayout, Coffee2StreamPackage):
    unity_versions = (UNITY,)


class HonjoTextureLeaf(SeaBedTextureArchive):
    variant = 'honjo-unity2021-native-textures-v1'
    projection_type = HonjoTextureProjection
    writer_type = HonjoTextureWriter


class HonjoTextureArchive(OffsetArchive):
    codec_id = 'vn_paranormasight_stream:honjo-texture-archive'
    variant = 'honjo-unity2021-offset-textures-v1'
    padding_alignment = 4

    def __init__(self, cancellation=None):
        leaf = HonjoTextureLeaf(cancellation)
        super().__init__(leaf, {'variant': leaf.variant}, cancellation)
