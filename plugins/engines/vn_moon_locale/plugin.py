from scriptneko.sdk import RasterImageCodec

from .compact_zip import CompactPolishZip
from .dialogue import MoonDialogue
from .zip_locale import MoonLocaleZip


def setup(context):
    context.register_archive_codec(MoonLocaleZip())
    context.register_archive_codec(CompactPolishZip())
    from .expanded_zip import CompactLocaleZip
    context.register_archive_codec(CompactLocaleZip())
    context.register_format(MoonDialogue())
    from .event_labels import MoonDialogueCommands
    context.register_format(MoonDialogueCommands())
    context.register_image_codec(RasterImageCodec('vn_moon_locale:png', version='1.0.0'))
    context.register_image_codec(RasterImageCodec('vn_moon_locale:jpeg', version='1.0.0'))

    from .reviewed import Story, Menu
    from .menu_zip import MenuLocaleZip
    context.register_archive_codec(MenuLocaleZip())
    context.register_format(Story())
    context.register_format(Menu())
