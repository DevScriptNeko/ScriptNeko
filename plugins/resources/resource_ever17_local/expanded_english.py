# SPDX-License-Identifier: GPL-3.0-only
"""Build-pinned additional glyphs verified against native Ever17 font atlases."""
from .english_mes import Ever17EnglishMes, TEXT_MAP

ADDITIONAL_GLYPHS = {192: '，', 226: '・', 366: 'Ψ', 497: 'し', 516: 'に', 519: 'の', 640: '海', 641: '月', 643: '空', 644: '秋', 645: '涼', 646: '時', 647: '鳥', 648: '水', 649: '無'}


class Ever17ExpandedEnglishMes(Ever17EnglishMes):
    format_id = 'resource_ever17_local:english-mes-expanded'
    config = {'variant': 'ever17-18121027-mes-english-preserved-v2'}
    text_map = TEXT_MAP | ADDITIONAL_GLYPHS
    reverse_map = {value: key for key, value in text_map.items()}
    assert len(reverse_map) == len(text_map)
