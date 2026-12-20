# SPDX-License-Identifier: GPL-3.0-only
from .inline_sn_sdk import RootDoubleInlineArchive, RootDoubleInlineScene


def setup(context):
    context.register_archive_codec(RootDoubleInlineArchive())
    context.register_format(RootDoubleInlineScene())
