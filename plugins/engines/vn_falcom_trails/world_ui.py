# SPDX-License-Identifier: GPL-3.0-only
"""Stock map/menu/tip fields whose native text role is independently corroborated."""

import re

from .extended_ui import SCHEMAS as PREVIOUS_SCHEMAS, TrailsExtendedUiFormat


ADDITIONAL = {
    't_help.tbl': {'HelpIconList': (56, {8: 'abbreviation', 24: 'label', 40: 'description'})},
    't_support_ability.tbl': {'SupportAbilityParam': (64, {48: 'name', 56: 'description'})},
    't_achievement.tbl': {
        'AchievementTableData': (96, {72: 'name', 80: 'description'}),
        'AchievementCategoryData': (16, {8: 'category'}),
        'PlayRecordData': (40, {16: 'name', 24: 'achievement', 32: 'goal'}),
    },
    't_place.tbl': {'PlaceTableData': (168, {96: 'name'})},
    't_mapjump.tbl': {
        'MapJumpAreaData': (56, {8: 'map-name'}),
        'MapJumpSpotData': (152, {16: 'spot-name'}),
    },
    't_shop.tbl': {'ShopInfo': (72, {8: 'name'})},
    't_chapter.tbl': {'ChapterParam': (88, {24: 'title', 32: 'heading', 40: 'ending'})},
    't_tips.tbl': {'TipsTableData': (56, {40: 'title', 48: 'text'})},
    't_dlc.tbl': {'DLCTableData': (64, {40: 'name', 48: 'description'})},
    't_condition_info.tbl': {
        'ConditionInfoTableData': (88, {8: 'state'}),
        'OverDriveEffect': (104, {
            48: 'description-1', 56: 'description-2', 64: 'description-3', 72: 'description-4',
            80: 'description-5', 88: 'description-6', 96: 'name',
        }),
    },
    't_btlsys.tbl': {
        'ATBonusParam': (40, {32: 'name'}),
        'TacticalBonus': (16, {8: 'name'}),
    },
    't_item.tbl': {'ItemKindParam2': (16, {8: 'category'})},
    't_minigame_card_battler.tbl': {'CardData': (24, {8: 'name'})},
    't_minigame_blackjack.tbl': {'BlackJackHelp': (16, {8: 'help'})},
    't_minigame_poker.tbl': {'PokerHelp': (16, {8: 'help'})},
}
SCHEMAS = {
    name: {**PREVIOUS_SCHEMAS.get(name, {}), **ADDITIONAL.get(name, {})}
    for name in sorted(set(PREVIOUS_SCHEMAS) | set(ADDITIONAL))
}


class TrailsWorldUiFormat(TrailsExtendedUiFormat):
    format_id = 'vn_falcom_trails:sky-first-world-ui'
    variant = 'world-ui'
    schemas = SCHEMAS
    structural_symbols = re.compile(r'\A◆|[+\-−](?=\d+%)')
