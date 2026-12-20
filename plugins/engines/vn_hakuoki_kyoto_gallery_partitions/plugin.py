# SPDX-License-Identifier: GPL-3.0-only
from .archive import KyotoOtherGalleryArchive
from .tables import TABLES

def setup(context):
    context.register_archive_codec(KyotoOtherGalleryArchive(TABLES))
