# SPDX-License-Identifier: GPL-3.0-only
from .archive import Arc7Codec
from .chapter import Chapters, Pages
from .tex import Texture

def setup(context):
    context.register_archive_codec(Arc7Codec())
    context.register_format(Pages())
    context.register_package_codec(Chapters())
    context.register_image_codec(Texture())
