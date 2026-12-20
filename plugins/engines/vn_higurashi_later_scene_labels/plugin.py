# SPDX-License-Identifier: GPL-3.0-only
from .labels import LabelTextures, MenuLabel


def setup(context):
    context.register_format(MenuLabel())
    context.register_package_codec(LabelTextures())
