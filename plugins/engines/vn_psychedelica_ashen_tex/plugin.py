# SPDX-License-Identifier: GPL-3.0-only
from .codec import AshenTexture
from .large import AshenLargeTiledTexture
from .sigless import SiglessLoadingTexture
from .font_atlas import FontAtlas


def setup(context):
    context.register_image_codec(AshenTexture())
    context.register_image_codec(AshenLargeTiledTexture())
    context.register_image_codec(SiglessLoadingTexture())

    context.register_image_codec(FontAtlas())
