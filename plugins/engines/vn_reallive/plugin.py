"""Independent opaque SEEN transport and explicit G00 image subsets."""
from scriptneko.sdk import SingleFileArchiveCodec

from .archive import SeenArchiveCodec
from .image_g00 import G00ImageCodec
from .image_g00_extended import G00ExtendedImageCodec


def setup(context):
    context.register_archive_codec(SeenArchiveCodec())
    context.register_archive_codec(SingleFileArchiveCodec('vn_reallive:single-file'))
    context.register_image_codec(G00ImageCodec())
    context.register_image_codec(G00ExtendedImageCodec())

