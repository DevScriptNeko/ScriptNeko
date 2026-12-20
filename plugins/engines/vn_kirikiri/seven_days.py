"""Exact Seven Days bilingual KAG branch adapter.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError, Unit

from .scenario import MAX_BYTES, MAX_UNITS, KagScenario

FORMAT = 'vn_kirikiri:seven-days-en'
VARIANT = 'seven-days-en-conditional-v1'
CONDITION = '[if exp="kag.FBFPrepareLanguage() == 0"]'
SPEAKER = re.compile(r'\[ps n=([^\s\[\]"\x27&%|\\]{1,128})(?: v=(?:"[a-zA-Z0-9_.-]{1,128}"|[a-zA-Z0-9_.-]{1,128}))?\]')
TAG = re.compile(r'\[(?:「|」|『|』|r)\]')
CONTROL = re.compile(r'[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff\[\]]')
MAX_SPAN = 8192


@dataclass(frozen=True)
class Span:
    key: str
    first: int
    last: int


def literal(value):
    return (type(value) is str and 0 < len(value) <= MAX_SPAN and bool(value.strip())
            and CONTROL.search(value) is None and value == value.strip(' \t')
            and not value.startswith(('@', ';', '*')))


class SevenDaysEnglish:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}):
            raise FormatError('config', 'Select the explicit Seven Days English branch')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES or not raw.startswith(b'\xff\xfe'):
            raise FormatError('encoding', 'Expected a bounded UTF-16LE BOM scenario')
        text, _, _ = KagScenario._decode(raw, 'utf-16-le')
        if any(char in text for char in '\v\f\x85\u2028\u2029'):
            raise FormatError('syntax', 'Unsupported scenario line delimiter')
        lines = text.splitlines(keepends=True)
        units, spans = [], []
        offset = 0
        for i, physical in enumerate(lines):
            start = offset
            offset += len(physical)
            if i < 1 or i + 3 >= len(lines) or lines[i - 1].strip() != CONDITION:
                continue
            if lines[i + 1].strip() != '[else]' or lines[i + 3].strip() != '[endif]':
                continue
            english = physical.rstrip('\r\n')
            right = len(english.rstrip(' \t'))
            if not english[:right].endswith('[c]'):
                continue
            if english.lstrip().startswith(('@', ';', '*')):
                continue
            end = right - len('[c]')
            left = len(english) - len(english.lstrip(' \t'))
            if left >= end:
                continue
            body = english[left:end]
            pieces = []
            cursor = 0
            for match in TAG.finditer(body):
                pieces.append((cursor, match.start()))
                cursor = match.end()
            pieces.append((cursor, len(body)))
            if any('[' in body[a:b] or ']' in body[a:b] for a, b in pieces):
                continue
            speaker = SPEAKER.fullmatch(lines[i - 2].strip()) if i >= 2 else None
            for number, (first, last) in enumerate(pieces):
                candidate = body[first:last]
                value = candidate.strip(' \t')
                if not literal(value):
                    continue
                if len(units) >= MAX_UNITS:
                    raise FormatError('limit', 'Scenario contains too many editable spans')
                key = f'line-{i + 1}-span-{number}'
                first += len(candidate) - len(candidate.lstrip(' \t'))
                spans.append(Span(key, start + left + first, start + left + first + len(value)))
                units.append(Unit(key, value, speaker=speaker[1] if speaker else None, order=len(units)))
        return Document(FORMAT, raw, tuple(units), tuple(spans))

    def render(self, document, translations, config):
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Expected an inspected scenario and a translation mapping')
        raw = document.raw
        baseline = self.parse(raw, config)
        if document != baseline:
            raise FormatError('snapshot', 'Scenario does not match the fresh native projection')
        sources = {unit.key: unit.source for unit in baseline.units}
        changes = {}
        total = 0
        for key in translations:
            if type(key) is not str or key not in sources or key in changes:
                raise FormatError('unknown_key', 'Invalid or repeated scenario span key')
            value = translations[key]
            if not literal(value):
                raise FormatError('literal', 'Replacement must preserve native controls and edge spacing')
            if value != sources[key]:
                total += len(value)
                if total > MAX_BYTES // 2:
                    raise FormatError('limit', 'Scenario replacement exceeds aggregate budget')
            changes[key] = value
        if document != baseline:
            raise FormatError('snapshot', 'Scenario changed during translation capture')
        if all(value == sources[key] for key, value in changes.items()):
            return raw
        original = raw[2:].decode('utf-16-le')
        pieces, offset = [], 0
        for span in baseline.state:
            if span.key in changes:
                pieces.extend((original[offset:span.first], changes[span.key]))
                offset = span.last
        pieces.append(original[offset:])
        try:
            output = b'\xff\xfe' + ''.join(pieces).encode('utf-16-le')
        except UnicodeError as error:
            raise FormatError('encoding', 'Replacement is not valid Unicode') from error
        fresh = self.parse(output, config)
        expected = [(unit.key, changes.get(unit.key, unit.source), unit.speaker) for unit in baseline.units]
        if [(unit.key, unit.source, unit.speaker) for unit in fresh.units] != expected:
            raise FormatError('syntax', 'Replacement would change the scenario projection')
        return output
