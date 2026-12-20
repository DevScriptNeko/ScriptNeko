# SPDX-License-Identifier: GPL-3.0-only
from .font_mask_atlas import FontMaskAtlas


def setup(context):
    context.register_image_codec(FontMaskAtlas())
