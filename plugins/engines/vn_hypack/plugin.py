# SPDX-License-Identifier: GPL-3.0-only
"""Register strict raw HyPack transport and the public standard raster adapter."""
from scriptneko.sdk import RasterImageCodec
from .archive import HyPackArchiveCodec


def setup(context):
    context.register_archive_codec(HyPackArchiveCodec())
    context.register_image_codec(RasterImageCodec("vn_hypack:raster", version="1.0.0"))
