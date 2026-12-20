# SPDX-License-Identifier: GPL-3.0-only
from .adapter import FixedIcon, ShellIcons


def setup(context):
    context.register_archive_codec(ShellIcons())
    context.register_image_codec(FixedIcon())
