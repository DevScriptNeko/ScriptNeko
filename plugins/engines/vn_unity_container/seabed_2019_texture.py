"""Private SeaBed2019.2 image candidate; loader/catalog qualification still required.

SPDX-License-Identifier: GPL-3.0-only
No registration or public compatibility claim is made by this module.
"""
import struct
from scriptneko.sdk import GameAssetError
from .texture import describe
from .naninovel_texture import NaninovelBlockTexture
from .letter_texture import field_positions, LetterRawTexture
from .somnium2_rgba_image import Somnium2LosslessRgbaImage
from .rgba_promotion_package import RgbaPhysicalPackage
from .seabed_serialized import SeaBedSerialized20, UNITY
from .rgba_promotion_storage import AppendUnityFSStorage
from .rgba_promotion_bundle import RgbaTextureBundle
from .seabed_snapshot_reader import sealed_nodes


class SeaBed2019Layout:
    unity_version = UNITY

    @classmethod
    def describe_texture(cls, prefix, unity_version, size):
        if unity_version != cls.unity_version:
            raise GameAssetError('variant', 'Select the exact SeaBed Unity2019.2.12f1 texture layout')
        layout = describe(prefix, unity_version, size, allow_blocks=True, allow_streaming_mipmaps=True)
        if layout.native_format not in (3, 4, 10, 12):
            raise GameAssetError('variant', 'Only reviewed RGB24/RGBA32/BC1/BC3 families are admitted')
        return layout


class SeaBed2019Raw(SeaBed2019Layout, NaninovelBlockTexture):
    codec_id = 'vn_unity_container:private-seabed2019-raw'
    variant = 'seabed2019-raw-private-v1'
    family = 'raw'
    validate_tail = staticmethod(LetterRawTexture.validate_tail)


class SeaBed2019RgbaImage(Somnium2LosslessRgbaImage):
    codec_id = 'vn_unity_container:private-seabed2019-rgba'
    variant = 'seabed2019-lossless-rgba-private-v1'
    unity_version = UNITY
    layout_type = SeaBed2019Layout
    raw_type = SeaBed2019Raw
    field_positions = staticmethod(field_positions)


class SeaBed2019Physical(SeaBed2019Layout, RgbaPhysicalPackage):
    codec_id = 'vn_unity_container:private-seabed2019-physical'
    unity_versions = (UNITY,)
    field_positions = staticmethod(field_positions)
    stream_fields = struct.Struct('<II')
    max_source = 0xffffffff

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.serialized = SeaBedSerialized20(cancellation)

    def inline_tail(self, source, offset, count):
        if count not in (0, 1, 2, 3, 12, 13, 14, 15):
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail


class SeaBed2019Storage(AppendUnityFSStorage):
    qualified_unity_version = UNITY
    scope_formats = (6,)
    scope_flags = (0x43,)
    data_methods = (0, 1, 2, 3)
    max_node = 512 * 1024**2
    range_cache_limit = 768 * 1024**2

    @staticmethod
    def _block_limit(method):
        return 256 * 1024**2

    @staticmethod
    def _stored_block_limit(method):
        return 260 * 1024**2


class SeaBed2019Bundle(RgbaTextureBundle):
    codec_id = 'vn_unity_container:private-seabed2019-bundle'
    variant = 'seabed2019-rgba-append-private-v1'
    serialized_versions = (20,)
    storage_type = SeaBed2019Storage
    writer_type = SeaBed2019Physical

    def streams(self, reader, index):
        return sealed_nodes(reader,index,self.bundle)


class SeaBed2019PatchLayout(SeaBed2019Layout):
    unity_version = '2019.2.14f1'


class SeaBed2019PatchRaw(SeaBed2019PatchLayout, SeaBed2019Raw):
    codec_id = 'vn_unity_container:private-seabed2019-patch-raw'
    variant = 'seabed2019-patch-raw-private-v1'


class SeaBed2019PatchImage(SeaBed2019RgbaImage):
    codec_id = 'vn_unity_container:private-seabed2019-patch-rgba'
    variant = 'seabed2019-patch-lossless-rgba-private-v1'
    unity_version = '2019.2.14f1'
    layout_type = SeaBed2019PatchLayout
    raw_type = SeaBed2019PatchRaw


class SeaBed2019PatchPhysical(SeaBed2019PatchLayout, SeaBed2019Physical):
    codec_id = 'vn_unity_container:private-seabed2019-patch-physical'
    unity_versions = ('2019.2.14f1',)


class SeaBed2019PatchStorage(SeaBed2019Storage):
    qualified_unity_version = '2019.2.14f1'


class SeaBed2019PatchBundle(SeaBed2019Bundle):
    codec_id = 'vn_unity_container:private-seabed2019-patch-bundle'
    variant = 'seabed2019-patch-rgba-append-private-v1'
    storage_type = SeaBed2019PatchStorage
    writer_type = SeaBed2019PatchPhysical
