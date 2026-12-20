# SPDX-License-Identifier: GPL-3.0-only
"""Explicit 0x1000 palette threshold; legacy 0x1002 streams stay separate.

Format facts: vn-tools/arc_unpacker src/dec/liar_soft/cg_decompress.cc,
commit456834ecf2e5686813802c37efd829310485c57d,
GPL-3.0-or-later. Independent implementation using our existing bounded codec.
No foreign implementation or game assets are incorporated.
"""
from collections.abc import Mapping
from . import wcg

CONFIG = {'variant': 'wcg-0271-palette-4096-v1'}


def index_layout(count):
    return (3, 7) if count < 0x1000 else (4, 15)


class LiarWcg4096(wcg.LiarWcg):
    codec_id = 'vn_liar_plain:wcg-palette-4096'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            wcg.fail('config', 'Select the explicit WCG 4096-palette threshold variant')

    @staticmethod
    def _unpack(raw):
        return wcg.unpack(raw, palette_layout=index_layout)

    @staticmethod
    def _pack(width, height, rgba, hints, *, magic=wcg.MAGIC):
        return wcg.pack(width, height, rgba, hints, magic=magic, palette_layout=index_layout)
