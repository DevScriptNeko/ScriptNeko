# SPDX-License-Identifier: GPL-3.0-only
"""Separate qualified extension for inventory, help, notebook and combat text."""

from collections.abc import Mapping
import re
from struct import error as StructError

from scriptneko.sdk import Document, FormatError, Unit

from . import codec, ui_wire
from .story_wire import require


EXTRA_FIELDS = {
    't_item.tbl': {'ItemTableData': (232, {200: 'name', 208: 'description'})},
    't_status.tbl': {'StatusParam': (416, {400: 'name'})},
    't_skill.tbl': {'SkillParam': (176, {152: 'name', 168: 'description'})},
    't_help.tbl': {'RealTimeHelpTableData': (24, {8: 'hint'})},
    't_minigame_card_battler.tbl': {'CardEffectText': (24, {8: 'title', 16: 'description'})},
    't_notemenu.tbl': {
        'NoteMainCategory': (24, {8: 'category', 16: 'heading'}),
        'NoteMainAffiliation': (16, {0: 'affiliation'}),
        'NoteMainHistory': (16, {0: 'history'}),
        'NoteBattleCategory': (24, {8: 'category', 16: 'heading'}),
        'NoteCookCategory': (32, {8: 'category', 16: 'short', 24: 'heading'}),
        'NoteHelpCategory': (32, {8: 'category', 16: 'heading', 24: 'short'}),
        'NoteMonsRecordData': (40, {32: 'description'}),
        'NoteCookItem': (56, {32: 'description'}),
    },
    't_itemhelp.tbl': {
        'ConditionHelpData': (40, {8: 'label', 16: 'name', 24: 'chance'}),
        'SkillEffectTypeHelpData': (24, {8: 'effect'}),
        'SkillEffectHelpData': (88, {8: 'name', 32: 'stat', 40: 'change', 72: 'duration', 80: 'chance'}),
        'AttrTypeHelpData': (24, {8: 'element'}),
        'SkillTypeHelpData': (24, {8: 'name'}),
        'SkillRangeHelpData': (40, {8: 'name', 24: 'short'}),
        'ItemKindHelpData': (32, {8: 'description', 24: 'name'}),
        'SkillItemStatusData': (48, {8: 'label', 16: 'name', 24: 'amount'}),
        'SkillTextArrayData': (24, {8: 'format'}),
    },
}

SCHEMAS = {
    name: {**ui_wire.SCHEMAS.get(name, {}), **EXTRA_FIELDS.get(name, {})}
    for name in sorted(set(ui_wire.SCHEMAS) | set(EXTRA_FIELDS))
}
PADDING = re.compile(r'\A[^\S\r\n]+|[^\S\r\n]+\Z')
SIGNED_VALUE = re.compile(r'[+\-−](?=%(?:[0-9]+\$)?[diufes])')


def document_member(config, *, schemas=SCHEMAS, variant='extended-ui'):
    if isinstance(config, Mapping) and set(config) == {'variant', 'member'} and config['variant'] == variant:
        member = config['member']
        if isinstance(member, str) and member in schemas:
            return member
    raise FormatError('config', 'Select a qualified Trails expanded UI table')


def projection(raw, config):
    return ui_wire.display_fields(raw, document_member(config), schemas=SCHEMAS)


def bind(stock):
    return codec.prefix_for((), {}) + stock


class TrailsExtendedUiFormat:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_falcom_trails:sky-first-expanded-ui'
    schemas = SCHEMAS
    variant = 'extended-ui'
    structural_symbols = None

    def member(self, config):
        return document_member(config, schemas=self.schemas, variant=self.variant)

    def validate_config(self, config):
        self.member(config)

    def parse(self, raw, config):
        try:
            prefix, labels, stock = codec.unpack(raw)
            require(not labels, 'A Trails UI table cannot declare actor aliases')
            rows = ui_wire.display_fields(stock, self.member(config), schemas=self.schemas)
        except (ValueError, TypeError, StructError) as error:
            raise FormatError('variant', 'Could not read the expanded Trails UI table') from error
        units = tuple(Unit(row.key, row.source, order=order) for order, row in enumerate(rows))
        return Document(self.format_id, raw, units, (prefix, stock))

    def render(self, document, translations, config):
        fresh = self.parse(document.raw, config)
        if fresh != document:
            raise FormatError('conflict', 'Trails UI table no longer matches its snapshot')
        allowed = {unit.key for unit in fresh.units}
        if translations.keys() - allowed:
            raise FormatError('unknown_key', 'Unknown Trails UI field')
        edits = {}
        for unit in fresh.units:
            if unit.key not in translations:
                continue
            target = translations[unit.key]
            if (not isinstance(target, str) or not target.strip() or '\0' in target
                    or codec.PLACEHOLDERS.findall(unit.source) != codec.PLACEHOLDERS.findall(target)
                    or SIGNED_VALUE.findall(unit.source) != SIGNED_VALUE.findall(target)
                    or (self.structural_symbols is not None and
                        self.structural_symbols.findall(unit.source) != self.structural_symbols.findall(target))
                    or PADDING.findall(unit.source) != PADDING.findall(target)):
                raise FormatError('placeholder', 'Translation must preserve native UI controls and field padding', unit.key)
            edits[unit.key] = target
        prefix, stock = fresh.state
        try:
            changed = ui_wire.replace(stock, self.member(config), edits, schemas=self.schemas)
        except (ValueError, StructError) as error:
            raise FormatError('render', 'Expanded Trails UI text cannot fit its native field') from error
        return prefix + changed
