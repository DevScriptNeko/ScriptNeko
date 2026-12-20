from scriptneko.sdk import RasterImageCodec

from .archive import DwPackArchive
from .edo_logo import EdoLogoArchive
from .dialogue import HakuokiDialogue
from .tid import TidTexture


def setup(context):
    context.register_archive_codec(DwPackArchive())
    context.register_archive_codec(EdoLogoArchive())
    context.register_format(HakuokiDialogue())
    context.register_image_codec(TidTexture())
    context.register_image_codec(RasterImageCodec('vn_dwpack:png', version='1.0.0'))
