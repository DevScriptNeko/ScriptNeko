# SPDX-License-Identifier: GPL-3.0-only
from .captions import ChronoNameCaptions
from .history_prompt import ChronoBackHistoryPrompt


def setup(context):
    context.register_format(ChronoNameCaptions())
    context.register_format(ChronoBackHistoryPrompt())
