"""Exact Unity 6 bundles used by the qualified Oxenfree Windows source.

SPDX-License-Identifier: GPL-3.0-only
"""
from .coffee2_stream_package import Coffee2StreamPackage
from .corpse_factory_texture import (
    CorpseFactoryBc1, CorpseFactoryBc3, CorpseFactoryBc7, CorpseFactoryTextureLayout,
)
from .extended_bundle import PlainUnityFSArchiveCodec
from .letter_xml_archive import CabSidecarArchive
from .seabed_texture_archive import SeaBedTextureArchive
from .texture_package import SerializedTexturePackageCodec

UNITY = '6000.0.59f2'


class OxenfreeDialogueArchive(CabSidecarArchive):
    codec_id = 'vn_unity_container:oxenfree-dialogue-archive'
    variant = 'oxenfree-unity6-dialogpackage-archive-v1'
    unity_version = UNITY

    @staticmethod
    def accepts(member):
        return member.state.class_id == 114


class OxenfreeTextureLayout(CorpseFactoryTextureLayout):
    unity_version = UNITY


class OxenfreeBc1(OxenfreeTextureLayout, CorpseFactoryBc1):
    codec_id = 'vn_unity_container:oxenfree-bc1'
    variant = 'oxenfree-texture2d-bc1-palette-v1'


class OxenfreeBc3(OxenfreeTextureLayout, CorpseFactoryBc3):
    codec_id = 'vn_unity_container:oxenfree-bc3'
    variant = 'oxenfree-texture2d-bc3-palette-v1'


class OxenfreeBc7(OxenfreeTextureLayout, CorpseFactoryBc7):
    codec_id = 'vn_unity_container:oxenfree-bc7'
    variant = 'oxenfree-texture2d-bc7-exact-v1'


class OxenfreeTextureProjection(OxenfreeTextureLayout, SerializedTexturePackageCodec):
    pass


class OxenfreeTextureWriter(OxenfreeTextureLayout, Coffee2StreamPackage):
    unity_versions = (UNITY,)


class OxenfreeTextureBundle(PlainUnityFSArchiveCodec):
    range_cache_limit = 96 * 1024**2

    @staticmethod
    def _block_limit(method):
        if method == 1:
            return 80 * 1024**2
        return PlainUnityFSArchiveCodec._block_limit(method)


class OxenfreeTextureArchive(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:oxenfree-texture-archive'
    variant = 'oxenfree-unity6-raw-bc-stream64-v1'
    projection_type = OxenfreeTextureProjection
    writer_type = OxenfreeTextureWriter

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.bundle = OxenfreeTextureBundle(cancellation)
