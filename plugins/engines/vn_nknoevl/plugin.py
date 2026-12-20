# SPDX-License-Identifier: GPL-3.0-only
"""Register the ordinary NKNOEVL container and public raster adapter."""
from .archive import NKArchiveCodec
from .dialogue import NKDialogue
from scriptneko.sdk import RasterImageCodec

def setup(context):
    context.register_archive_codec(NKArchiveCodec())
    context.register_image_codec(RasterImageCodec('vn_nknoevl:raster',version='1.0.0'))
    context.register_format(NKDialogue())
