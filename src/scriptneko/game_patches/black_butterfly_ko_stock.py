# SPDX-License-Identifier: GPL-3.0-only
"""Exact Korean Black Butterfly stock patch writer."""

from functools import partial

from . import black_butterfly_zh_hans_stock as common
from .black_butterfly_ko_pins import STOCK


PROFILE = ('profile_psychedelica_black_butterfly_cjk:windows-steam-865820-ko-v1', '1.2.0')
STORY, FONT, GRAPHIC = 'Data/KOR/Script/Script.pck', 'Data/KOR/FontK.pck', 'Data/KOR/Menu/MV002.tex'
OUTPUT_LIMITS = {STORY: 16 * 1024**2, FONT: 48 * 1024**2, GRAPHIC: 4 * 1024**2}

selected = partial(common.selected, identity=PROFILE, source_locale="ko", stock=STOCK,
                   output_limits=OUTPUT_LIMITS)
write = partial(common.write, stock=STOCK, output_limits=OUTPUT_LIMITS, graphic=GRAPHIC,
                story=STORY, font=FONT, font_member="FontK_data.tex")
