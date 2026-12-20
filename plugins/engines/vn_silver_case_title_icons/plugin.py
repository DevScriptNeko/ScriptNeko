# SPDX-License-Identifier: GPL-3.0-only

from .layout import ExactTitleArchive


def setup(context):
    context.register_archive_codec(ExactTitleArchive())
