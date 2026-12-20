"""Unity 2017.4.36f1 raw and DXT5 texture bundle projection.

SPDX-License-Identifier: GPL-3.0-only
"""
from scriptneko.sdk import GameAssetError

from .coffee2_stream_package import Coffee2StreamPackage
from .seabed_texture_archive import SeaBedTextureArchive
from .texture import Layout as RawLayout, describe as describe_raw
from .texture_bc3 import UNITY, Layout as Bc3Layout, describe as describe_bc3
from .texture_package import SerializedTexturePackageCodec


class BuriedTextureLayout:
    @staticmethod
    def describe_texture(prefix, unity_version, size):
        if unity_version != UNITY:
            raise GameAssetError('variant', 'Unsupported Buried Stars Unity texture layout')
        try:
            return describe_raw(prefix, unity_version, size)
        except GameAssetError:
            return describe_bc3(prefix, unity_version, size)

    @staticmethod
    def member_name(name, layout):
        if layout.native_format == 12:
            return name.removesuffix('.texture2d') + '.bc3.texture2d'
        return name


class BuriedTextureProjection(BuriedTextureLayout, SerializedTexturePackageCodec):
    pass


class BuriedTextureWriter(BuriedTextureLayout, Coffee2StreamPackage):
    unity_versions = (UNITY,)
    offset_format = 'I'


class BuriedTextureArchive(SeaBedTextureArchive):
    codec_id = 'vn_unity_container:buried-texture-archive'
    variant = 'buried-unity2017-raw-bc3-stream32-v1'
    projection_type = BuriedTextureProjection
    writer_type = BuriedTextureWriter

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        _, layout_fields = self._proof_schema[RawLayout]
        self._proof_schema[Bc3Layout] = (14, layout_fields)
