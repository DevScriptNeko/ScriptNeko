# SPDX-License-Identifier: GPL-3.0-only
from .native import WillCompactGalleryArchive


def setup(context):
    context.register_archive_codec(WillCompactGalleryArchive())
