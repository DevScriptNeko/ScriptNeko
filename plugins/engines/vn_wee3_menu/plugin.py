# SPDX-License-Identifier: GPL-3.0-only

from .menu_captions import LegacyMenusText
from .menu_archive import MenuArchive


MENU_CONFIG = {'variant': 'wee3-legacy-system-menus-v1', 'shape_sha256': '0ba9d0aae5031a82796e014b4dca9e6b75e31701d2b455ebaf46e3360f90c2e4'}


def setup(context):
    context.register_format(LegacyMenusText())
    context.register_archive_codec(MenuArchive(MENU_CONFIG))
