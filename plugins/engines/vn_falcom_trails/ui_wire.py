# SPDX-License-Identifier: GPL-3.0-only
"""Bounded pointer edits for identified player-facing Trails table fields."""

from dataclasses import dataclass
from struct import pack_into, unpack_from

from . import story_wire, table_wire
from .story_wire import cstring, require


SCHEMAS = {
    't_text.tbl': {'TextTableData': (16, {8: 'value'})},
    't_books.tbl': {
        'BooksTitle': (24, {8: 'title'}),
        'BooksText': (24, {8: 'body'}),
        'BooksCategory': (24, {8: 'category'}),
    },
    't_help.tbl': {
        'HelpTitle': (24, {8: 'title'}),
        'HelpPage': (32, {16: 'body', 24: 'heading'}),
    },
    't_quest.tbl': {
        'QuestRank': (24, {8: 'rank'}),
        'QuestTitle': (104, {8: 'title', 16: 'giver', 88: 'completion'}),
        'QuestText': (32, {8: 'description'}),
        'NaviText': (56, {8: 'direction', 16: 'heading'}),
    },
    't_minigame_blackjack.tbl': {'BlackJackMessage': (24, {8: 'message'})},
    't_minigame_poker.tbl': {'PokerMessage': (24, {8: 'message'})},
    't_minigame_card_battler.tbl': {
        'CardBattlerMessage': (24, {8: 'message'}),
        'LogText': (16, {8: 'event'}),
    },
}


@dataclass(frozen=True)
class DisplayField:
    key: str
    at: int
    source: str


def display_fields(raw, member, *, schemas=SCHEMAS):
    selected = schemas[member]
    sections = table_wire.index(raw)
    data_at = max(section.end for section in sections if section.rows)
    require(all(sum(section.name == name for section in sections) == 1 for name in selected),
            'Native table is missing or duplicates a qualified section')
    result = []
    for section in sections:
        if section.name not in selected:
            continue
        width, fields = selected[section.name]
        require(section.stride == width, 'Native UI section width differs')
        for index, beginning in enumerate(range(section.at, section.end, section.stride)):
            for relative, role in fields.items():
                at = beginning + relative
                offset, = unpack_from('<Q', raw, at)
                if offset == 0:
                    continue
                require(data_at <= offset < len(raw), 'Native display text points into a fixed record')
                source = cstring(raw, offset)
                if story_wire.visible(source):
                    result.append(DisplayField(f'{section.name}.{index}.{role}', at, source))
    return tuple(result)


def replace(raw, member, translations, *, schemas=SCHEMAS):
    entries = display_fields(raw, member, schemas=schemas)
    by_key = {entry.key: entry for entry in entries}
    require(translations.keys() <= by_key.keys(), 'Unknown native table field')
    output = bytearray(raw)
    for key, target in translations.items():
        entry = by_key[key]
        if target == entry.source:
            continue
        require(isinstance(target, str) and target.strip() and '\0' not in target,
                'Invalid native display field')
        encoded = target.encode('utf-8')
        require(len(encoded) < 64 * 1024 and len(output) + len(encoded) + 1 <= table_wire.LIMIT,
                'Native display field exceeds its bound')
        pack_into('<Q', output, entry.at, len(output))
        output.extend(encoded + b'\0')
    fresh = display_fields(bytes(output), member, schemas=schemas)
    require([(entry.key, entry.at, entry.source) for entry in fresh] ==
            [(entry.key, entry.at, translations.get(entry.key, entry.source)) for entry in entries],
            'Fresh native display fields differ')
    return bytes(output)
