# SPDX-License-Identifier: GPL-3.0-only
from .codec import PackedBgraTexture
from .sigless import SiglessLoadingTexture
from .font_atlas import FontAtlas
from .compact_pck import CompactPck


def setup(context):
    context.register_image_codec(PackedBgraTexture())
    context.register_image_codec(SiglessLoadingTexture())

    context.register_image_codec(FontAtlas())
    context.register_archive_codec(CompactPck())
