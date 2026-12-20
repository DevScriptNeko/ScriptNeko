# SPDX-License-Identifier: GPL-3.0-only
from .layout import BirthTitleIcons, BirthTitleDib, BirthTitlePng

def setup(context):
    context.register_archive_codec(BirthTitleIcons())
    context.register_image_codec(BirthTitleDib())
    context.register_image_codec(BirthTitlePng())
