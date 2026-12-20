# SPDX-License-Identifier: GPL-3.0-only
"""Register the exact Slay LA8 atlas codec."""

from .wide_atlas import SlayWideAtlas
from .english_ui import SlayEnglishUi
from .polish_ui import SlayPolishUi
from .polish_gallery_virtual import SlayGalleryFallbacks, SlayVirtualGalleryRpa


def setup(context):
    context.register_image_codec(SlayWideAtlas())
    context.register_format(SlayEnglishUi())
    context.register_format(SlayPolishUi())
    context.register_format(SlayGalleryFallbacks())
    context.register_archive_codec(SlayVirtualGalleryRpa())
