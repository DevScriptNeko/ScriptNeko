# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec,RasterImageCodec
from .archive import Textures
from .qoi import Atlas
from .text import Dialogue
from .display import Display
from .package import Scripts

def setup(context):
    context.register_archive_codec(Textures())
    context.register_archive_codec(SingleFileArchiveCodec('vn_cosmic_wheel:loose',version='1.0.0'))
    context.register_image_codec(Atlas())
    context.register_image_codec(RasterImageCodec('vn_cosmic_wheel:png',version='1.0.0'))
    context.register_format(Dialogue())
    context.register_format(Display())
    context.register_package_codec(Scripts())
