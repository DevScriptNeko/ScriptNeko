# SPDX-License-Identifier: GPL-3.0-only
"""Register exact Danganronpa V3 clear-container codecs."""
import json
from pathlib import Path

from .cpk_spc_nested import CpkSpcMixedNested
from .packed_texture import PackedMipImage
from .stx import StxText
from .wrd_text import WrdInlineText


def setup(context):
    root = Path(__file__).resolve().parent
    direct = json.loads((root / 'direct-catalog.json').read_bytes())
    nested = json.loads((root / 'nested-catalog.json').read_bytes())
    context.register_archive_codec(CpkSpcMixedNested(image_catalogs=direct, nested_catalogs=nested))
    context.register_format(StxText())
    context.register_format(WrdInlineText())
    context.register_image_codec(PackedMipImage())
