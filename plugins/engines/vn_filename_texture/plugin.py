# SPDX-License-Identifier: GPL-3.0-only
from .texture import TextureImageCodec
from .archive import FilenameArchiveCodec
from .stsc import Stsc4, Stsc7
from scriptneko.sdk import SingleFileArchiveCodec

def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_filename_texture:loose',version='1.0.0'))
    context.register_archive_codec(FilenameArchiveCodec())
    context.register_image_codec(TextureImageCodec())
    context.register_format(Stsc4())
    context.register_format(Stsc7())
