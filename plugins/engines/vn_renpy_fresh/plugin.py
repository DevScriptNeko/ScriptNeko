# SPDX-License-Identifier: GPL-3.0-only
from .english import English
def setup(context):
    context.register_format(English())
    from .gif import Rectangles
    context.register_image_codec(Rectangles())
