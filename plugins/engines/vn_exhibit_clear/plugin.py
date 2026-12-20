# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec
from .plain_table_codec import PlainLocaleTable
from .window_caption_codec import WindowCaptionCodec


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_exhibit_clear:loose', version='1.0.0'))
    context.register_format(PlainLocaleTable())
    context.register_format(WindowCaptionCodec())
