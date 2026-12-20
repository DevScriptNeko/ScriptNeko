# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec

from .ng_exgr_graphics import NgBc7
from .ng_graphic_projection import NgGraphicsArchive
from .ng_system_graphics import NgSystemArchive, NgSystemBc7

from .qualified_event_text import ClearEventArchive, ClearEventText


def setup(context):
    context.register_archive_codec(NgGraphicsArchive())
    context.register_image_codec(NgBc7())
    context.register_archive_codec(NgSystemArchive())
    context.register_archive_codec(SingleFileArchiveCodec('vn_spirit_hunter_ng_bra:loose-credit-mp4', version='1.0.0'))
    context.register_image_codec(NgSystemBc7())
    context.register_archive_codec(ClearEventArchive())
    context.register_format(ClearEventText())
