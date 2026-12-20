# SPDX-License-Identifier: GPL-3.0-only
from .locale_stills import SummerLocaleStillsArchive, SummerOrdinalArchive


def setup(context):
    context.register_archive_codec(SummerLocaleStillsArchive())
    context.register_archive_codec(SummerOrdinalArchive())
