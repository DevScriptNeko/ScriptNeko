# SPDX-License-Identifier: GPL-3.0-only
from .english import English
from .bitmap import Bitmap


def setup(context):
    context.register_format(English())
    context.register_image_codec(Bitmap())
