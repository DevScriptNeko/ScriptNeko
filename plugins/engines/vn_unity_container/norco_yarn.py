"""NORCO's English Yarn dialogue, preserved in its native CSV envelopes.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections import defaultdict
from dataclasses import dataclass
import re

from scriptneko.sdk import Diagnostic, Document, FormatError, Unit
from .csv_literals import Cell, rows
from .freeze import configuration, mapping
from .simple_textasset import decode, encode
from .snapshot import same
from .yarn_bundle import pack, unpack
from .yarn_textasset import CSV_CONFIG, LINE_ID

UNITY = '2020.3.49f1'
VARIANT = 'norco-english-yarn-control-spans-v1'
CONFIG = {'variant': VARIANT, 'unity_version': UNITY}
SPEAKER = re.compile(r'([A-Za-z][A-Za-z0-9_ .-]{0,63}):[ ]*')
LOCAL_ID = re.compile(r'[A-Za-z][A-Za-z0-9_-]{1,119}')
CONTROL = re.compile(r'@@[^@\r\n]+@@|</?(?:i|color)>|<color=[^<>\r\n]+>|\{\d+\}|\$[A-Za-z0-9_]+')
OPAQUE = frozenset('@<>[]{}$^%#\\\r\n\t:')
CROSS_SCENE_CONFLICTS = frozenset({'line:021413d'})


def split_line(value):
    speaker = SPEAKER.match(value)
    return (speaker.group(), speaker.group(1), value[speaker.end():]) if speaker else ('', None, value)


def signature(value):
    if type(value) is not str or not 0 < len(value) <= 65536 or value.lstrip().startswith(('->', '//')):
        return None
    text = CONTROL.sub('', value)
    if (not text.strip() or any(char in OPAQUE or ord(char) < 32 or ord(char) == 127 for char in text)):
        return None
    start = len(value) - len(value.lstrip())
    end = len(value.rstrip())
    return tuple((match.group(), match.start() == start, match.end() == end)
                 for match in CONTROL.finditer(value))


@dataclass(frozen=True)
class Occurrence:
    table: int
    cell: Cell
    prefix: str
    speaker: str | None
    value: str


@dataclass(frozen=True)
class Snapshot:
    entries: tuple
    groups: tuple
    protected: int


class NorcoYarn:
    api_version, version, format_id = 1, '1.0.0', 'vn_unity_container:norco-yarn'

    @staticmethod
    def validate_config(config):
        try:
            safe = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid NORCO format configuration') from error
        if safe != CONFIG:
            raise FormatError('config', 'Pin the NORCO English Yarn profile')

    def parse(self, raw, config):
        self.validate_config(config)
        entries, groups = unpack(raw), defaultdict(list)
        for table, (_, body) in enumerate(entries):
            native = decode(body)
            source = rows(native.text)
            header = next(source, None)
            if header is None or [cell.value for cell in header[1]] != CSV_CONFIG['headers']:
                raise FormatError('csv', 'Invalid NORCO Yarn headers')
            seen = set()
            for _, cells in source:
                if len(cells) == 1 and not cells[0].value:
                    continue
                if len(cells) != 5 or not cells[0].value or cells[0].value in seen:
                    raise FormatError('csv', 'Missing or duplicate NORCO line ID')
                ident, cell = cells[0].value, cells[1]
                seen.add(ident)
                prefix, speaker, value = split_line(cell.value)
                groups[ident].append(Occurrence(table, cell, prefix, speaker, value))
        protected, selected, units = 0, [], []
        for ident, copies in groups.items():
            first = copies[0]
            if (ident in CROSS_SCENE_CONFLICTS or not (LINE_ID.fullmatch(ident) or LOCAL_ID.fullmatch(ident))
                    or any((copy.prefix, copy.value) != (first.prefix, first.value) for copy in copies)
                    or signature(first.value) is None):
                protected += 1
                continue
            selected.append((ident, tuple(copies)))
            units.append(Unit(ident, first.value, speaker=first.speaker, order=len(units)))
        diagnostics = (Diagnostic('protected_ids', 'Conflicting and unsupported lines remain unchanged',
                                  severity='info'),) if protected else ()
        return Document(self.format_id, raw, tuple(units), Snapshot(entries, tuple(selected), protected), diagnostics)

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            raise FormatError('snapshot', 'Invalid NORCO document')
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            raise FormatError('snapshot', 'Native NORCO projection changed')
        try:
            changes = mapping(translations)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid NORCO translations') from error
        known = dict(baseline.state.groups)
        updates = defaultdict(list)
        for key, value in changes.items():
            if key not in known or signature(value) != signature(known[key][0].value):
                raise FormatError('controls', 'NORCO replacements must preserve every native control and speaker')
            for copy in known[key]:
                if value == copy.value:
                    continue
                cell = copy.cell
                encoded = copy.prefix + value
                if cell.quoted or ',' in encoded or '"' in encoded:
                    encoded = '"' + encoded.replace('"', '""') + '"'
                updates[copy.table].append((cell.start, cell.end, encoded))
        result = []
        for table, (key, body) in enumerate(baseline.state.entries):
            if table in updates:
                native = decode(body)
                pieces, cursor = [], 0
                for start, end, value in sorted(updates[table]):
                    pieces.extend((native.text[cursor:start], value))
                    cursor = end
                pieces.append(native.text[cursor:])
                body = encode(native, ''.join(pieces))
            result.append((key, body))
        packed = pack(tuple(result))
        fresh = self.parse(packed, config)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
                (u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units]:
            raise FormatError('snapshot', 'NORCO rebuild changed native line identities or attribution')
        return packed
