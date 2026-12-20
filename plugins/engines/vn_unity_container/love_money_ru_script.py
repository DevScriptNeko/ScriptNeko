# SPDX-License-Identifier: GPL-3.0-only
"""Edit only documented direct Russian scenario literals and their fixed source IDs."""
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import mapping
from .love_money_text import CONTROLS, MAX_ROWS, SCENARIO_ROW
from .simple_textasset import decode, encode
from .snapshot import same


FORMAT = 'vn_unity_container:love-money-ru-native-literals'
VARIANT = 'love-money-ru-plain-labeled-literals-v1'
LITERAL = re.compile(r'"((?:[^"\\\r\n]|\\[^\r\n])*)"(?=[ \t]*[{}]?[ \t]*(?:[\r\n]|\Z))')
MAX_LITERAL = 65536


@dataclass(frozen=True)
class Span:
    start: int
    stop: int


def parse(raw):
    asset = decode(raw)
    if not asset.text.startswith('label '):
        raise FormatError('variant', 'Expected an installed LMR native scenario')
    units, spans = [], []
    keys = set()
    for line in SCENARIO_ROW.finditer(asset.text):
        key, speaker = line.groups()
        literal = LITERAL.match(asset.text, line.end())
        if literal is None or key in keys or len(keys) >= MAX_ROWS:
            raise FormatError('variant', 'Source scenario literal grammar or native identity changed')
        value = literal[1]
        if not value.strip() or len(value) > MAX_LITERAL:
            raise FormatError('literal', 'The native scenario has an empty or oversized literal')
        keys.add(key)
        spans.append(Span(*literal.span(1)))
        units.append(Unit(key, value, speaker=speaker, order=len(units)))
    return Document(FORMAT, raw, tuple(units), (asset, tuple(spans)))


def encode_literals(document, edits):
    source, spans = document.state
    allowed = {unit.key for unit in document.units}
    if edits.keys() - allowed:
        raise FormatError('key', 'Unknown native Russian scenario literal')
    previous = 0
    body = []
    for unit, span in zip(document.units, spans, strict=True):
        value = edits.get(unit.key, unit.source)
        if value == unit.source:
            continue
        if (type(value) is not str or not value.strip() or len(value) > MAX_LITERAL
                or not LITERAL.fullmatch('"' + value + '"')
                or CONTROLS.findall(unit.source) != CONTROLS.findall(value)):
            raise FormatError('literal', 'Preserve the quoted value and native control sequences')
        body.extend((source.text[previous:span.start], value))
        previous = span.stop
    if not body:
        return source.raw
    result = encode(source, ''.join((*body, source.text[previous:])))
    fresh = parse(result)
    if [(unit.key, unit.source, unit.speaker) for unit in fresh.units] != [
        (unit.key, edits.get(unit.key, unit.source), unit.speaker) for unit in document.units
    ]:
        raise FormatError('identity', 'Edited Russian scenario changed source identifiers')
    return result


def canonical(orig, edit):
    old, new = parse(orig), parse(edit)
    if [(unit.key, unit.speaker) for unit in old.units] != [(unit.key, unit.speaker) for unit in new.units]:
        raise FormatError('identity', 'Edited Russian scenario changed source narrator links')
    changes = {y.key: y.source for x, y in zip(old.units, new.units, strict=True) if x.source != y.source}
    if encode_literals(old, changes) != edit:
        raise FormatError('identity', 'Edited Russian scenario changed opaque commands')


class LoveMoneyRussianScript:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if dict(config) != {'variant': VARIANT}:
            raise FormatError('config', 'Select exact installed Russian scenario literals')

    def parse(self, raw, config):
        self.validate_config(config)
        return parse(raw)

    def render(self, document, edits, config):
        self.validate_config(config)
        fresh = parse(document.raw)
        if not same(fresh, document):
            raise FormatError('snapshot', 'Russian scenario snapshot changed')
        return encode_literals(fresh, mapping(edits, MAX_ROWS))
