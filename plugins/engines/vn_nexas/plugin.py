# SPDX-License-Identifier: GPL-3.0-only
"""NeXAS engine adapters. Exact game profiles are data-only."""
from scriptneko.sdk import RasterImageCodec, SingleFileArchiveCodec

from .archive import NexasPac4
from .baldr_large_movie import BaldrLargeMovieBaseline
from .baldr_config import BaldrConfigTables
from .baldr_mek import MekDescription
from .bmp_padding import NexasBmpPadding
from .controlled import NexasControlledDialogue
from .fil_plane import FilPlane
from .pac3 import NexasPac3
from .scenario import NexasDialogue


def setup(context):
    context.register_archive_codec(NexasPac4())
    context.register_archive_codec(NexasPac3())
    context.register_format(NexasDialogue())
    context.register_format(NexasControlledDialogue())
    context.register_image_codec(RasterImageCodec('vn_nexas:raster'))
    context.register_image_codec(NexasBmpPadding())
    context.register_format(BaldrConfigTables())
    context.register_image_codec(FilPlane())
    context.register_format(MekDescription())
    context.register_archive_codec(SingleFileArchiveCodec('vn_nexas:baldr-opening2-baseline'))
    context.register_archive_codec(SingleFileArchiveCodec('vn_nexas:baldr-opening-baseline'))
    context.register_archive_codec(BaldrLargeMovieBaseline())
