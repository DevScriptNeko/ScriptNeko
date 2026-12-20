# SPDX-License-Identifier: GPL-3.0-only
"""Private ScriptNeko format adapter for qualified Trails native members."""

import json
import re
from collections.abc import Mapping
from struct import Struct, error as StructError

from scriptneko.sdk import Document, FormatError, Unit

from . import story_wire, table_wire, ui_wire
from .story_wire import require


MAGIC = b'SNTS\x01'
HEADER = Struct('<5sI')
MAX_ACTOR_BYTES = 256 * 1024
PLACEHOLDERS = re.compile(
    story_wire.CONTROL.pattern + r'|\\|\r\n|[\r\n]|%%|%(?:[0-9]+\$)?[-+#0]*(?:[0-9]+)?'
    r'(?:\.[0-9]+)?[diuoxXfFeEgGaAcsSpn](?!\w)|\{(?:[0-9]+|[A-Za-z_][A-Za-z0-9_]*)(?::[^{}]+)?\}'
)


def settings(config):
    if not isinstance(config, Mapping):
        raise FormatError('config', 'Trails text settings must be a mapping')
    variant = config.get('variant')
    member = config.get('member')
    if variant == 'ui' and isinstance(member, str) and member in ui_wire.SCHEMAS and set(config) == {'variant', 'member'}:
        return variant, member
    if variant in ('scp', 'active-voice') and set(config) == {'variant'}:
        return variant, None
    raise FormatError('config', 'Select a qualified Trails story, subtitle or UI member')


def projection(raw, variant, member):
    if variant == 'scp':
        rows, (_total, _matched, rejected) = story_wire.view(raw, include_choices=True)
        require(rejected == 0, 'Native executable operands differ from their declaration')
        return tuple((row.key, row.source, row.speaker_id) for row in rows)
    if variant == 'active-voice':
        return tuple((str(row.row), row.subtitle, row.actors[0] if len(row.actors) == 1 else None)
                     for row in table_wire.active_voice(raw) if row.subtitle.strip())
    return tuple((row.key, row.source, None) for row in ui_wire.display_fields(raw, member))


def binding_data(actors):
    return json.dumps(sorted(actors.items()), ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def bind(native, config, names_native=None):
    """Project one native file and the relevant names from its locale's stock name table."""
    variant, member = settings(config)
    names, _conflicting = table_wire.names(names_native) if names_native is not None else ({}, set())
    return prefix_for(projection(native, variant, member), names) + native


def prefix_for(rows, names):
    labels = {actor: names[actor] for _, _, actor in rows if actor in names}
    encoded = binding_data(labels)
    require(len(encoded) <= MAX_ACTOR_BYTES, 'Native actor subset exceeds the projection bound')
    return HEADER.pack(MAGIC, len(encoded)) + encoded


def unpack(raw):
    signature, size = HEADER.unpack_from(raw)
    boundary = HEADER.size + size
    require(signature == MAGIC and 2 <= size <= MAX_ACTOR_BYTES and boundary < len(raw),
            'Invalid Trails native projection header')
    encoded = raw[HEADER.size:boundary]
    labels = dict(json.loads(encoded))
    require(all(type(actor) is int and 0 <= actor < 2**32 and actor not in table_wire.NO_ACTOR
                and isinstance(name, str) and name.strip() and '\0' not in name
                for actor, name in labels.items()) and binding_data(labels) == encoded,
            'Invalid native actor projection')
    return raw[:boundary], labels, raw[boundary:]


def native(raw):
    """Return game-native bytes for replacement by the qualified FPAC adapter."""
    return unpack(raw)[2]


class TrailsStoryFormat:
    api_version = 1
    format_id = 'vn_falcom_trails:sky-first-native-text'
    version = '1.0.0'

    def validate_config(self, config):
        settings(config)

    def parse(self, raw, config):
        variant, member = settings(config)
        try:
            prefix, names, stock = unpack(raw)
            rows = projection(stock, variant, member)
            require(names.keys() <= {actor for _, _, actor in rows}, 'Native actor projection is unrelated to this member')
        except (ValueError, TypeError, StructError) as error:
            raise FormatError('variant', 'Could not read the qualified Trails native text layout') from error
        units = tuple(Unit(key, source, speaker=names.get(identity), order=i)
                      for i, (key, source, identity) in enumerate(rows))
        return Document(self.format_id, raw, units, (prefix, stock))

    def render(self, document, translations, config):
        variant, member = settings(config)
        fresh = self.parse(document.raw, config)
        if fresh != document:
            raise FormatError('conflict', 'Trails text snapshot differs from its native member')
        by_key = {unit.key: unit for unit in fresh.units}
        for key, target in translations.items():
            if key not in by_key:
                raise FormatError('unknown_key', 'Unknown Trails text identifier', str(key))
            if (not isinstance(target, str) or not target.strip() or '\0' in target
                    or PLACEHOLDERS.findall(by_key[key].source) != PLACEHOLDERS.findall(target)):
                raise FormatError('placeholder', 'Translation must preserve native controls and placeholders', key)
        prefix, stock = fresh.state
        ordered = {unit.key: translations[unit.key] for unit in fresh.units if unit.key in translations}
        try:
            if variant == 'scp':
                changed = story_wire.replace(stock, ordered, include_choices=True)
            elif variant == 'active-voice':
                changed = table_wire.replace_active_voice(stock, {int(key): value for key, value in ordered.items()})
            else:
                changed = ui_wire.replace(stock, member, ordered)
        except (ValueError, TypeError, StructError) as error:
            raise FormatError('render', 'Trails translation does not fit its qualified native member') from error
        return prefix + changed
