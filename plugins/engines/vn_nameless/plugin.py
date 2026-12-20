# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec,RasterImageCodec
from .archive import V9
from .text import Tables
from .texture import Texture

def setup(context):
    context.register_archive_codec(V9())
    context.register_format(Tables())
    context.register_image_codec(Texture())
    context.register_archive_codec(SingleFileArchiveCodec('vn_nameless:loose',version='1.0.0'))
    context.register_image_codec(RasterImageCodec('vn_nameless:bmp',version='1.0.0'))
