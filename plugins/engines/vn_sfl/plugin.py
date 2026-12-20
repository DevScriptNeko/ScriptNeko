# SPDX-License-Identifier: GPL-3.0-only
from .text import Dialogue
from .display import Display
from .archive import Textures
from .qoi import Atlas
from scriptneko.sdk import SingleFileArchiveCodec, RasterImageCodec

def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_sfl:loose',version='1.0.0'))
    context.register_format(Dialogue())
    context.register_format(Display())
    context.register_archive_codec(Textures())
    context.register_image_codec(Atlas())
    context.register_image_codec(RasterImageCodec('vn_sfl:raster',version='1.0.0'))
