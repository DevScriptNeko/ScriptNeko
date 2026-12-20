# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace

from scriptneko.sdk import SingleFileArchiveCodec
from plugins.vn_higurashi_stock_source_turns.provider import StockAuthoredTurns

from .full_package import ProjectedMenu, ReiPackage
from .managed_ui import ManagedUI
from .opaque import ExactBlackBC1
from .witness import WITNESSES


class ExactCast(StockAuthoredTurns):
    format_id = "vn_rei_managed_ui:known-stock-turn-expansion"

    def __init__(self):
        super().__init__(WITNESSES)

    def _parse(self, raw, config):
        native, shown = super()._parse(raw, config)
        return native, replace(shown, format_id=self.format_id)


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec("vn_rei_managed_ui:loose", version="1.0.0"))
    context.register_format(ManagedUI())
    context.register_format(ExactCast())
    context.register_image_codec(ExactBlackBC1())
    context.register_package_codec(ReiPackage())
    context.register_format(ProjectedMenu())
