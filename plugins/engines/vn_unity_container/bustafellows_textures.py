"""Exact BUSTAFELLOWS Unity 2018 graphics bundles. SPDX-License-Identifier: GPL-3.0-only"""
from .coffee2_stream_package import Coffee2StreamPackage
from .corpse_factory_texture import CorpseFactoryBc7, CorpseFactoryTextureLayout
from .seabed_texture_archive import SeaBedTextureArchive
from .texture_package import SerializedTexturePackageCodec

UNITY = '2018.4.1f1'


class BustafellowsTextureLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class BustafellowsBc7(BustafellowsTextureLayout, CorpseFactoryBc7):
    codec_id = 'vn_unity_container:bustafellows-bc7'
    variant = 'bustafellows-texture2d-bc7-exact-v1'


class BustafellowsTextureProjection(BustafellowsTextureLayout, SerializedTexturePackageCodec):
    pass


class BustafellowsTextureWriter(BustafellowsTextureLayout, Coffee2StreamPackage):
    unity_versions = (UNITY,)
    offset_format = 'I'


class BustafellowsTextureArchive(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:bustafellows-texture-archive'
    variant = 'bustafellows-unity2018-bc7-stream32-v1'
    projection_type = BustafellowsTextureProjection
    writer_type = BustafellowsTextureWriter


class BustafellowsRootWriter(Coffee2StreamPackage):
    unity_versions = ('2022.3.32f1',)


class BustafellowsRootTextures(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:bustafellows-root-textures'
    variant = 'bustafellows-unity2022-raw-named-sidecars-v1'
    writer_type = BustafellowsRootWriter
    single_group = False

    @staticmethod
    def source_resources(member, resources):
        return tuple(name for name in resources if name == member.name + '.resS')
