"""Exact native streamed textures for Somnium 2. SPDX-License-Identifier: GPL-3.0-only."""
from .coffee2_stream_package import Coffee2StreamPackage
from .corpse_factory_texture import CorpseFactoryTextureLayout, CorpseFactoryBc1, CorpseFactoryBc3, CorpseFactoryBc7
from .seabed_texture_archive import SeaBedTextureArchive
from .texture_package import SerializedTexturePackageCodec

UNITY = '2020.3.30f1'


class Somnium2TexturePackage(Coffee2StreamPackage):
    codec_id = 'vn_unity_container:somnium2-streamed-textures'
    unity_versions = (UNITY,)


class Somnium2TextureLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class Somnium2TextureProjection(Somnium2TextureLayout, SerializedTexturePackageCodec):
    pass


class Somnium2TextureWriter(Somnium2TextureLayout, Somnium2TexturePackage):
    pass


class Somnium2TextureBundle(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:somnium2-texture-bundle'
    variant = 'somnium2-unity2020-native-textures-v1'
    writer_type = Somnium2TextureWriter
    projection_type = Somnium2TextureProjection


class Somnium2Bc1(Somnium2TextureLayout, CorpseFactoryBc1):
    codec_id = 'vn_unity_container:somnium2-bc1'
    variant = 'somnium2-unity2020-bc1-palette-v1'


class Somnium2Bc3(Somnium2TextureLayout, CorpseFactoryBc3):
    codec_id = 'vn_unity_container:somnium2-bc3'
    variant = 'somnium2-unity2020-bc3-palette-v1'


class Somnium2Bc7(Somnium2TextureLayout, CorpseFactoryBc7):
    codec_id = 'vn_unity_container:somnium2-bc7'
    variant = 'somnium2-unity2020-bc7-exact-v1'
