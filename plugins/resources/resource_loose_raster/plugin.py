# SPDX-License-Identifier: GPL-3.0-only
"""Register public host primitives for independently qualified loose images."""
from scriptneko.sdk import RasterImageCodec, SingleFileArchiveCodec


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('resource_loose_raster:single-file', version='1.0.0'))
    context.register_image_codec(RasterImageCodec('resource_loose_raster:raster', version='1.0.0'))
