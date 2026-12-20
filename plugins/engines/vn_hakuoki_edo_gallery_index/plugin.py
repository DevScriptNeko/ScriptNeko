# SPDX-License-Identifier: GPL-3.0-only
from .archive import EdoGalleryArchive
from .tables import TABLES
from .edo_game7_raster_archive import EdoGame7RasterArchive

def setup(context):
    context.register_archive_codec(EdoGalleryArchive(TABLES))
    context.register_archive_codec(EdoGame7RasterArchive(TABLES))
