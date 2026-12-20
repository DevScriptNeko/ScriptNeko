# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace

from plugins.vn_higurashi_stock_source_turns.provider import StockAuthoredTurns

from .opaque import ExactBlackBC1
from .ch8_opaque import ExactChapter8BlackBC1
from .opaque_late import ExactLateBlackBC1
from .witness import WITNESSES


class ExpandedClosedTurns(StockAuthoredTurns):
    format_id = "vn_higurashi5_exact_opaque:exact-closed-turns"

    def __init__(self):
        super().__init__(WITNESSES)

    def _parse(self, raw, config):
        native, view = super()._parse(raw, config)
        return native, replace(view, format_id=self.format_id)


from .opaque_hou_plus import HouPlusOpaqueBC1

def setup(context):
    context.register_image_codec(HouPlusOpaqueBC1())
    context.register_format(ExpandedClosedTurns())
    context.register_image_codec(ExactBlackBC1())
    context.register_image_codec(ExactLateBlackBC1())
    context.register_image_codec(ExactChapter8BlackBC1())
