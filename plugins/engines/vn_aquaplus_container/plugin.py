"""Register the independent SDAT transports and explicitly qualified RGBA TEX."""
from .archive import SteamSDATCodec
from .archive_ordinal import OrdinalSteamSDATCodec
from .texture import SteamTextureCodec


def setup(context):
    context.register_archive_codec(SteamSDATCodec())
    context.register_archive_codec(OrdinalSteamSDATCodec())
    context.register_image_codec(SteamTextureCodec())
