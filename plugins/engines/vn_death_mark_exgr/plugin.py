# SPDX-License-Identifier: GPL-3.0-only
"""Register the exact unprotected EXGr plane projections and carriers."""
from .death_mark1_bgra import DeathMarkBgra
from .death_mark1_exgr_zip import DeathMarkAllGraphicsZip, DeathMarkGraphicZip
from .death_mark1_indexed_bmp import DeathMarkIndexedBitmap
from .death_mark1_animation_package import DeathMarkAnimationZip
from .death_mark1_ui_package import DeathMarkUiPackage
from .death_mark1_ui_dds import DeathMarkUiDds
from .death_mark1_loose_exgr import DeathMarkLooseExgr
from .death_mark1_ui_package import DeathMarkPortraits

from .exf1_sdk import Exf1Mask, Exf1SelectedAlpha

from .exgr_palette_sdk import DeathMarkPaletteRGB, DeathMarkPaletteZip, DeathMarkPaletteYpac

def setup(context):
    context.register_archive_codec(DeathMarkGraphicZip())
    context.register_archive_codec(DeathMarkAllGraphicsZip())
    context.register_image_codec(DeathMarkIndexedBitmap())
    context.register_image_codec(DeathMarkBgra())
    context.register_package_codec(DeathMarkAnimationZip())
    context.register_package_codec(DeathMarkUiPackage())
    context.register_image_codec(DeathMarkUiDds())
    context.register_archive_codec(DeathMarkLooseExgr())
    context.register_package_codec(DeathMarkPortraits())
    context.register_archive_codec(Exf1SelectedAlpha())
    context.register_image_codec(Exf1Mask())
    context.register_archive_codec(DeathMarkPaletteZip())
    context.register_package_codec(DeathMarkPaletteYpac())
    context.register_image_codec(DeathMarkPaletteRGB())
