"""Private exact2021/2022 SeaBed LDR components; not a public loader claim.

SPDX-License-Identifier: GPL-3.0-only
Alpha8 font/mask pixels retain their native white-RGB projection contract.
"""
from scriptneko.sdk import GameAssetError
from .texture import describe
from .naninovel_texture import NaninovelBlockTexture
from .somnium2_rgba_image import Somnium2LosslessRgbaImage, fields
from .rgba_promotion_package import RgbaPhysicalPackage
from .rgba_promotion_bundle import RgbaTextureBundle
from .rgba_promotion_storage import AppendUnityFSStorage
from .seabed_snapshot_reader import sealed_nodes


class SeaBed2021Layout:
    unity_version = '2021.1.7f1'

    @classmethod
    def describe_texture(cls, prefix, unity_version, size):
        if unity_version != cls.unity_version:
            raise GameAssetError('variant', 'Select the exact reviewed SeaBed2021/2022 LDR layout')
        layout = describe(prefix, unity_version, size, allow_blocks=True, allow_streaming_mipmaps=True)
        if layout.native_format not in (1, 3, 4, 10, 12):
            raise GameAssetError('variant', 'Only reviewed Alpha8/RGB24/RGBA32/BC1/BC3 families are admitted')
        return layout


class SeaBed2021Raw(SeaBed2021Layout, NaninovelBlockTexture):
    codec_id = 'vn_unity_container:private-seabed2021-raw'
    variant = 'seabed2021-raw-private-v1'
    family = 'raw'

    @staticmethod
    def validate_tail(tail):
        if len(tail) not in (0, 1, 2, 3, 16, 17, 18, 19) or any(tail):
            raise GameAssetError('variant', 'Only reviewed zero-padding and empty StreamingInfo are admitted')


class SeaBed2021Image(Somnium2LosslessRgbaImage):
    codec_id = 'vn_unity_container:private-seabed2021-rgba'
    variant = 'seabed2021-lossless-rgba-private-v1'
    unity_version = '2021.1.7f1'
    layout_type = SeaBed2021Layout
    raw_type = SeaBed2021Raw
    field_positions = staticmethod(fields)


class SeaBed2021Physical(SeaBed2021Layout, RgbaPhysicalPackage):
    codec_id = 'vn_unity_container:private-seabed2021-physical'
    unity_versions = ('2021.1.7f1',)

    def inline_tail(self, source, offset, count):
        if count not in (0, 1, 2, 3, 16, 17, 18, 19):
            return None
        tail = self.serialized.read(source, offset, count)
        return None if any(tail) else tail


class SeaBed2021Storage(AppendUnityFSStorage):
    qualified_unity_version = '2021.1.7f1'
    scope_formats = (6, 7, 8)
    scope_flags = (0x43, 0x243)
    data_methods = (0, 1, 2, 3)
    max_node = 512 * 1024**2
    range_cache_limit = 768 * 1024**2

    @staticmethod
    def _block_limit(method):
        return 512 * 1024**2

    @staticmethod
    def _stored_block_limit(method):
        return 520 * 1024**2


class SeaBed2021Bundle(RgbaTextureBundle):
    codec_id = 'vn_unity_container:private-seabed2021-bundle'
    variant = 'seabed2021-rgba-append-private-v1'
    storage_type = SeaBed2021Storage
    writer_type = SeaBed2021Physical

    def streams(self, reader, index):
        return sealed_nodes(reader,index,self.bundle)


class SeaBed2022Layout(SeaBed2021Layout):
    unity_version = '2022.1.20f1'


class SeaBed2022Raw(SeaBed2022Layout, SeaBed2021Raw):
    codec_id = 'vn_unity_container:private-seabed2022-raw'
    variant = 'seabed2022-raw-private-v1'


class SeaBed2022Image(SeaBed2021Image):
    codec_id = 'vn_unity_container:private-seabed2022-rgba'
    variant = 'seabed2022-lossless-rgba-private-v1'
    unity_version = '2022.1.20f1'
    layout_type = SeaBed2022Layout
    raw_type = SeaBed2022Raw


class SeaBed2022Physical(SeaBed2022Layout, SeaBed2021Physical):
    codec_id = 'vn_unity_container:private-seabed2022-physical'
    unity_versions = ('2022.1.20f1',)


class SeaBed2022Storage(SeaBed2021Storage):
    qualified_unity_version = '2022.1.20f1'


class SeaBed2022Bundle(SeaBed2021Bundle):
    codec_id = 'vn_unity_container:private-seabed2022-bundle'
    variant = 'seabed2022-rgba-append-private-v1'
    storage_type = SeaBed2022Storage
    writer_type = SeaBed2022Physical
