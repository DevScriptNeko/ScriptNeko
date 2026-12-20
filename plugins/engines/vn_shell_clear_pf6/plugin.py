# SPDX-License-Identifier: GPL-3.0-only
from .adapter import ClearPf6, FixedPng, HelpLabel


def setup(context):
    context.register_archive_codec(ClearPf6())
    context.register_format(HelpLabel())
    context.register_image_codec(FixedPng())
