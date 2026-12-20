# SPDX-License-Identifier: GPL-3.0-only
"""Register the qualified plain Propeller assets."""

from scriptneko.sdk import SingleFileArchiveCodec

from .mgr import PropellerMgr
from .compact_stock_mgr import CompactStockMgr, CompactLargeStockMgr
from .large_mgr import PropellerLargeMgr
from .mpk import PropellerMpk
from .compact_mirrored_mpk import CompactMirroredTokyoMpk
from .msc import TokyoBabelMsc, TokyoBabelMscMultipartVoice
from .publisher_cast import TokyoBabelMscPublisherCast
from .authored_source_roles import TokyoBabelAuthoredSourceRoles
from .msc_chapter_titles import TokyoBabelMscChapterTitles
from .inline_authored_label import TokyoBabelInlineAuthoredLabel
from .vix_thumbnails import VixThumbnails


def setup(context):
    host = context.host
    checkpoint = (lambda: host.invocation.cancellation.check()) if host is not None else None
    context.register_archive_codec(PropellerMpk(checkpoint))
    context.register_archive_codec(CompactMirroredTokyoMpk(checkpoint))
    context.register_archive_codec(SingleFileArchiveCodec('vn_propeller_plain:mpeg-loose'))
    context.register_image_codec(PropellerMgr())
    context.register_image_codec(CompactStockMgr())
    context.register_image_codec(CompactLargeStockMgr())
    context.register_image_codec(PropellerLargeMgr())
    context.register_format(TokyoBabelMsc())
    context.register_format(TokyoBabelMscMultipartVoice())
    context.register_format(TokyoBabelMscPublisherCast())
    context.register_format(TokyoBabelAuthoredSourceRoles())
    context.register_format(TokyoBabelMscChapterTitles())
    from .msc_chapter_titles import TokyoBabelDisplayLabels
    context.register_format(TokyoBabelDisplayLabels())
    context.register_format(TokyoBabelInlineAuthoredLabel())
    context.register_image_codec(VixThumbnails())
