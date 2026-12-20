# SPDX-License-Identifier: GPL-3.0-only
from .locale_font import CjkFontAtlas


def setup(context):
    context.register_image_codec(CjkFontAtlas())
