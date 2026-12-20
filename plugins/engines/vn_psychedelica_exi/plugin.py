from .sdk import ExiArchiveCodec, ExiRawTexture
from .ashen_streamed import AshenStreamedArchive


def setup(context):
    context.register_archive_codec(ExiArchiveCodec())
    context.register_image_codec(ExiRawTexture())

    context.register_archive_codec(AshenStreamedArchive())
