# SPDX-License-Identifier: GPL-3.0-only
from .icon import ChronoShellIcon


def setup(context):
    context.register_image_codec(ChronoShellIcon())
