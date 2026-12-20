"""Exact Unity 6000.0.31f1 texture routes for No Sleep For Kaname Date.

SPDX-License-Identifier: GPL-3.0-only
"""
from .coffee2_stream_package import Coffee2StreamPackage
from .corpse_factory_texture import (
    CorpseFactoryBc1, CorpseFactoryBc3, CorpseFactoryBc7, CorpseFactoryTextureLayout,
)
from .seabed_texture_archive import SeaBedTextureArchive
from .texture_package import SerializedTexturePackageCodec

UNITY = '6000.0.31f1'


class NoSleepTextureLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class NoSleepBc1(NoSleepTextureLayout, CorpseFactoryBc1):
    codec_id = 'vn_unity_container:nosleep-bc1'
    variant = 'nosleep-texture2d-bc1-palette-v1'


class NoSleepBc3(NoSleepTextureLayout, CorpseFactoryBc3):
    codec_id = 'vn_unity_container:nosleep-bc3'
    variant = 'nosleep-texture2d-bc3-palette-v1'


class NoSleepBc7(NoSleepTextureLayout, CorpseFactoryBc7):
    codec_id = 'vn_unity_container:nosleep-bc7'
    variant = 'nosleep-texture2d-bc7-exact-v1'


class NoSleepProjection(NoSleepTextureLayout, SerializedTexturePackageCodec):
    pass


class NoSleepWriter(NoSleepTextureLayout, Coffee2StreamPackage):
    unity_versions = (UNITY,)


class NoSleepTextureArchive(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:nosleep-texture-archive'
    variant = 'nosleep-unity6-raw-bc-stream64-v1'
    projection_type = NoSleepProjection
    writer_type = NoSleepWriter
