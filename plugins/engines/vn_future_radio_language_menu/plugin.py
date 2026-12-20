# SPDX-License-Identifier: GPL-3.0-only
from .language_menu_ui import FutureRadioLanguageLabel, FutureRadioLanguageMenuArchive


def setup(context):
    context.register_format(FutureRadioLanguageLabel())
    context.register_archive_codec(FutureRadioLanguageMenuArchive())
