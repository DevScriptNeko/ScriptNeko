# SPDX-License-Identifier: GPL-3.0-only
"""Exact fixed-width authoring for two clear ExHIBIT UI tables."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

FIELDS = re.compile(rb'(?P<slot>[0-9]{1,3}|\+)\t(?P<text>[^\t]*)(?P<suffix>.*)\Z')
PLACEHOLDER = re.compile(rb'%[0-9v]?')
ASCII_LETTER = re.compile(rb'[A-Za-z]')
KNOWN_NON_ASCII = (b'\x81\x79', b'\x81\x7a')


@dataclass(frozen=True)
class Field:
    row: int
    slot: int
    ordinal: int
    offset: int
    text: bytes


def fields(raw, owner):
    """Find byte spans while keeping separators, comments and control fields intact."""
    assert raw.endswith(b'\r\n') and b'\x00' not in raw
    assert raw.decode('cp932').encode('cp932') == raw
    section, slot, ordinal, offset = None, None, 0, 0
    totals = Counter()
    selected = []
    for row, line in enumerate(raw[:-2].split(b'\r\n'), 1):
        if line in (b'.value', b'.message'):
            section, slot = line, None
        elif not line.strip() or line.lstrip().startswith(b';'):
            totals['non_data_lines'] += 1
        else:
            assert section is not None
            item = FIELDS.fullmatch(line)
            assert item
            token, body, suffix = (item[key] for key in ('slot', 'text', 'suffix'))
            if token == b'+':
                assert owner == 'ExHIBIT.EN' and section == b'.message' and slot is not None
                ordinal += 1
                totals['continuations'] += 1
            else:
                slot, ordinal = int(token), 0
                assert slot <= (127 if section == b'.message' else 15)
                totals['message_ids' if section == b'.message' else 'numeric_values'] += 1
            if suffix:
                assert owner == 'RESIDENT.EN' and suffix.lstrip(b'\t ').startswith(b';')
                totals['inline_comments'] += 1
            if not body.strip():
                totals['blank_data_fields'] += 1
            elif section == b'.message':
                if owner == 'RESIDENT.EN' and 1 <= slot <= 7:
                    totals['held_font_selectors'] += 1
                else:
                    assert owner == 'ExHIBIT.EN' or 9 <= slot <= 15
                    selected.append(Field(row, slot, ordinal, offset + item.start('text'), body))
        offset += len(line) + 2
    assert offset == len(raw)
    return selected, totals


def structural_tokens(body):
    tokens = Counter((match.start(), match[0]) for match in PLACEHOLDER.finditer(body))
    tokens.update((match.start(), match[0]) for mark in KNOWN_NON_ASCII for match in re.finditer(mark, body))
    for idx, byte in enumerate(body):
        if byte < 32 or byte == 127:
            raise ValueError('Control byte inside replacement field')
        if byte > 127 and not any(start <= idx < start + len(token) for start, token in tokens):
            raise ValueError('Unknown non-ASCII sequence')
    return tokens


def replace(body, updated):
    if len(body) != len(updated) or structural_tokens(body) != structural_tokens(updated):
        raise ValueError('Fixed-width localization controls changed')
    if (len(body)-len(body.lstrip()), len(body)-len(body.rstrip())) != (
            len(updated)-len(updated.lstrip()), len(updated)-len(updated.rstrip())):
        raise ValueError('Whitespace at message boundaries changed')
    return updated


FORM = 'vn_exhibit_clear:plaintext-menu-tables'
SCOPE = {
    'ExHIBIT.EN': (7522, 130, '7b2b189dfae8d78e64681fa15cd534c2e92043a0263c52014ac501d6134ef46e'),
    'RESIDENT.EN': (1206, 7, '29ed2c223d449aed346fa94e0efdd1049de761c67af8155e5b361f72db6aea72'),
}


def field_key(field):
    return f'ui-{field.slot:03}-{field.ordinal:02}'


class PlainLocaleTable:
    api_version = 1
    format_id = FORM
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or set(config) != {'carrier'} or config['carrier'] not in SCOPE:
            raise FormatError('config', 'Choose an exact clear English UI table')

    def parse(self, raw, config):
        self.validate_config(config)
        carrier = config['carrier']
        size, count, masked_pin = SCOPE[carrier]
        if type(raw) is not bytes or len(raw) != size:
            raise FormatError('size', 'The clear English table size differs')
        try:
            selected, _ = fields(raw, carrier)
            masked = bytearray(raw)
            units = []
            for field in selected:
                held = {idx for at, token in structural_tokens(field.text) for idx in range(at, at+len(token))}
                for idx in range(len(field.text)-len(field.text.lstrip(b' ')), len(field.text.rstrip(b' '))):
                    if idx not in held:
                        masked[field.offset+idx] = 0
                units.append(Unit(field_key(field), field.text.decode('cp932'), order=len(units)))
        except (AssertionError, ValueError) as error:
            raise FormatError('integrity', 'The English table structure differs') from error
        if len(units) != count or sha256(masked).hexdigest() != masked_pin:
            raise FormatError('integrity', 'Bytes outside the qualified English fields changed')
        return Document(self.format_id, raw, tuple(units), tuple(selected))

    def render(self, document, translations, config):
        if not isinstance(document, Document) or not isinstance(translations, Mapping):
            raise FormatError('contract', 'An English table snapshot and translations are required')
        original = self.parse(document.raw, config)
        if original != document or original.state != document.state:
            raise FormatError('snapshot', 'The English table snapshot changed')
        if set(translations) - {unit.key for unit in original.units}:
            raise FormatError('key', 'Unrecognized English message field')
        target = bytearray(original.raw)
        for entry in original.state:
            key = field_key(entry)
            if key not in translations:
                continue
            text = translations[key]
            if type(text) is not str:
                raise FormatError('text', 'Expected a message string', key)
            try:
                updated = text.encode('cp932', 'strict')
                if updated.decode('cp932') != text:
                    raise ValueError('Non-canonical CP932')
                replace(entry.text, updated)
            except ValueError as error:
                raise FormatError('literal', 'Preserve the CP932 byte width and placeholder layout', key) from error
            target[entry.offset:entry.offset+len(updated)] = updated
        reopened = self.parse(bytes(target), config)
        if {u.key:u.source for u in reopened.units} != {u.key:translations.get(u.key,u.source) for u in original.units}:
            raise FormatError('projection', 'An English message differed during reopening')
        return reopened.raw
