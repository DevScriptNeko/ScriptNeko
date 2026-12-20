"""Container and explicit PNG registration; profiles and script codecs are separate."""
from .archive import MpkArchiveCodec
from .image_png import MagesPngCodec
from .dds_bc3 import DdsBC3PaletteCodec
from .dds_bc3_recompress import DdsBC3RecompressCodec
from .zlib_archive import MpkZlibArchiveCodec


def setup(context):
    context.register_archive_codec(MpkArchiveCodec())
    context.register_archive_codec(MpkZlibArchiveCodec())
    context.register_image_codec(MagesPngCodec())
    context.register_image_codec(DdsBC3PaletteCodec())
    context.register_image_codec(DdsBC3RecompressCodec())
    from .sprite_assets import SpriteArchive, SpriteImage
    context.register_archive_codec(SpriteArchive())
    context.register_image_codec(SpriteImage())
    from .steam_sprite_assets import SteamSpriteArchive, SteamSpriteImage
    context.register_archive_codec(SteamSpriteArchive())
    context.register_image_codec(SteamSpriteImage())
    from .sg0_sprites import ZeroSpriteArchive, ZeroSpriteImage
    from .sg0_dds import ZeroDds
    context.register_archive_codec(ZeroSpriteArchive())
    context.register_image_codec(ZeroSpriteImage())
    context.register_image_codec(ZeroDds())
