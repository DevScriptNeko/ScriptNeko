# SPDX-License-Identifier: GPL-3.0-only
"""Register independently implemented plain PAC2 and strict EPA graphics."""
from .archive import PAC2ArchiveCodec
from .epa import EPAImageCodec
from scriptneko.sdk import RasterImageCodec


def setup(context):
    context.register_archive_codec(PAC2ArchiveCodec())
    context.register_image_codec(EPAImageCodec())
    context.register_image_codec(RasterImageCodec('vn_pjadv:raster', version='1.0.0'))
