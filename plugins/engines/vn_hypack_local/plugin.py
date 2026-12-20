# SPDX-License-Identifier: GPL-3.0-only
from .archive import Archive
from .pictures import Pictures
from .scene import Scene
from .rain import Rain
from .song import Song

def setup(context):
    context.register_archive_codec(Archive())
    context.register_image_codec(Pictures('vn_hypack_local:raster',version='1.0.0'))
    context.register_format(Scene())
    context.register_format(Rain())
    context.register_format(Song())
