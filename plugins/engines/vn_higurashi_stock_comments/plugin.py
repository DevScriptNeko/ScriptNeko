# SPDX-License-Identifier: GPL-3.0-only
from .adapter import StockCommentSpeakers
from .direct_introductions import DirectIntroductions


def setup(context):
    context.register_format(StockCommentSpeakers())
    context.register_format(DirectIntroductions())
