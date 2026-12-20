# SPDX-License-Identifier: GPL-3.0-only
from .icon import OurLifeLauncherIcon


def setup(context):
    context.register_image_codec(OurLifeLauncherIcon())
