# SPDX-License-Identifier: GPL-3.0-only
from .combined_sn_sdk import RootDoubleCombinedArchive, RootDoubleCombinedScene


def setup(context):
    context.register_archive_codec(RootDoubleCombinedArchive())
    context.register_format(RootDoubleCombinedScene())
