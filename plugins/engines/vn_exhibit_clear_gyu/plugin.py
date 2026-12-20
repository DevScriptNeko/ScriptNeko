# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec
from .codec import ClearGyuPalette


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_exhibit_clear_gyu:loose', version='1.0.0'))
    context.register_image_codec(ClearGyuPalette())
