# SPDX-License-Identifier: GPL-3.0-only
"""Expose only explicit authored Russian fields in the native UI table."""
from functools import partial

from .love_money_es_ui import LoveMoneySpanishUI, LoveMoneySpanishUIArchive, canonical


FORMAT = 'vn_unity_container:love-money-ui-ru'
ARCHIVE = 'vn_unity_container:love-money-ui-ru-archive'
VARIANT = 'love-money-ui-translation-xml-ru-v1'


class LoveMoneyRussianUI(LoveMoneySpanishUI):
    format_id = FORMAT
    variant = VARIANT
    locale = 'ru'


class LoveMoneyRussianUIArchive(LoveMoneySpanishUIArchive):
    codec_id = ARCHIVE
    format_id = FORMAT
    variant = VARIANT
    locale = 'ru'
    replacement_guard = staticmethod(partial(canonical, locale='ru', identity=FORMAT))
