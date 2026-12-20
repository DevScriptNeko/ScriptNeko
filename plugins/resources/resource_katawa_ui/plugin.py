# SPDX-License-Identifier: GPL-3.0-only
from .katawa_english_ui import KatawaEnglishUi


def setup(context):
    context.register_format(KatawaEnglishUi())
