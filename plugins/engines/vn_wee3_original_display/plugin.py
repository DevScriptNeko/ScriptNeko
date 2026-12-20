# SPDX-License-Identifier: GPL-3.0-only

from .legacy_display_archive import VisibleNamesArchive
from .legacy_display_names import LegacyVisibleNames


def setup(context):
    context.register_archive_codec(VisibleNamesArchive())
    context.register_format(LegacyVisibleNames())
