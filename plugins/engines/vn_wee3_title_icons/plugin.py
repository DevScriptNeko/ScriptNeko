# SPDX-License-Identifier: GPL-3.0-only

from .layout import WeeArchiveCodec, WeeLegacyIcon24


def setup(context):
    context.register_archive_codec(WeeArchiveCodec())
    context.register_image_codec(WeeLegacyIcon24())
