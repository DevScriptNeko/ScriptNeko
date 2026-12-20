"""Register only the external VA11 dialect and public loose-file transport."""
from scriptneko.sdk import RasterImageCodec, SingleFileArchiveCodec
from .native_atlas_archive import Va11TexturePages
from .scenario_va11 import Va11Script


def setup(context):
    context.register_format(Va11Script())
    context.register_archive_codec(SingleFileArchiveCodec('vn_gamemaker:loose'))
    context.register_archive_codec(Va11TexturePages())
    context.register_image_codec(RasterImageCodec('vn_gamemaker:va11-native-png'))
