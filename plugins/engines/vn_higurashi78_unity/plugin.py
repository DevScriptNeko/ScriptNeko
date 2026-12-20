# SPDX-License-Identifier: GPL-3.0-only
from .native import IMAGE, StockImage, StockTextures


def setup(context):
    context.register_package_codec(StockTextures())
    for family in IMAGE:
        context.register_image_codec(StockImage(family))
