# SPDX-License-Identifier: GPL-3.0-only
from .supplemental_sdk import RootDoubleExtraArchive, RootDoubleExtraScene


def setup(context):
    context.register_archive_codec(RootDoubleExtraArchive())
    context.register_format(RootDoubleExtraScene())
