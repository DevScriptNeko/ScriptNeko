# SPDX-License-Identifier: GPL-3.0-only
"""Exact Simplified Chinese Ashen Hawk stock patch writer."""

from functools import partial

from . import black_butterfly_zh_hans_stock as common
from .ashen_hawk_zh_hans_pins import STOCK


PROFILE = ('profile_psychedelica_ashen_hawk_cjk:windows-steam-865830-zh-hans-v1', '1.1.0')
STORY, FONT, GRAPHIC = 'Data/CHN/Script/Script.pck', 'Data/CHN/FontC0.pck', 'Data/CHN/Menu/OPT_SYSTEM.tex'
OUTPUT_LIMITS = {STORY: 16 * 1024**2, FONT: 40 * 1024**2, GRAPHIC: 4 * 1024**2}

selected = partial(common.selected, identity=PROFILE, source_locale="zh-Hans", stock=STOCK,
                   output_limits=OUTPUT_LIMITS)
write = partial(common.write, stock=STOCK, output_limits=OUTPUT_LIMITS, graphic=GRAPHIC,
                story=STORY, font=FONT, font_member="Font_data0.tex", story_dialect="stsc7")
