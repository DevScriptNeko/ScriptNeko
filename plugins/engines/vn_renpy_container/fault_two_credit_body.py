# SPDX-License-Identifier: GPL-3.0-only
"""Literal body spans in exact Fault Two translation credits, preserving display structure."""

from collections.abc import Mapping
from dataclasses import dataclass
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit


CONFIG = {'variant': 'fault-two-utf8-credit-body-v1'}
HEADING = re.compile(r'=== [a-z_]{2,30}')
FONT_LINE = re.compile(r'(\{font=[A-Za-z0-9/_.-]{1,96}\})([^{}]+)(\{/font\})')
SECTION_IDS = ('simplified_chinese', 'korean', 'spanish', 'russian')


@dataclass(frozen=True)
class Credit:
    key: str
    line: int
    start: int
    stop: int


def safe(text):
    return (0 < len(text) <= 160 and text == text.strip() and text[0] not in '=-'
            and not any(c in '{}[]' or unicodedata.category(c).startswith('C') for c in text))


class FaultTwoCreditBody:
    api_version, version = 1, '1.0.0'
    format_id = 'vn_renpy_container:fault-two-credit-body'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Fault Two credit body format')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 100 <= len(raw) <= 32 * 1024 or not raw.endswith(b'\n'):
            raise FormatError('data', 'Invalid Fault Two credit file length or separator')
        try:
            content = raw.decode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Fault Two credits require strict UTF-8') from error
        lines = content[:-1].split('\n')
        if len(lines) != 34 or not HEADING.fullmatch(lines[0]):
            raise FormatError('structure', 'Expected 34 native credit lines and a leading section')
        units, marks = [], []
        headings = []
        blanks = tags = 0
        for line, text in enumerate(lines):
            if HEADING.fullmatch(text):
                headings.append(text[4:])
                continue
            if not text:
                blanks += 1
                continue
            match = FONT_LINE.fullmatch(text)
            start, stop = match.span(2) if match else (0, len(text))
            source = text[start:stop]
            if not safe(source):
                raise FormatError('text', 'Unsupported Fault Two credit control or literal shape')
            tags += bool(match)
            key = f'credits-line-{line + 1:02d}'
            units.append(Unit(key, source, order=len(units)))
            marks.append(Credit(key, line, start, stop))
        if (tuple(headings), blanks, tags) != (SECTION_IDS, 7, 2):
            raise FormatError('structure', 'Expected four sections, seven blanks and two native font wrappers')
        return Document(self.format_id, raw, tuple(units), (tuple(lines), tuple(marks)))

    def render(self, document, translations, config):
        checked = self.parse(document.raw, config)
        if checked != document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Supply the original Fault Two credit document and text mapping')
        lines, marks = checked.state
        known = {mark.key: mark for mark in marks}
        edits = list(lines)
        for key, value in translations.items():
            if key not in known or type(value) is not str or not safe(value):
                raise FormatError('text', 'Credit body targets need plain text and a known source line')
            mark = known[key]
            edits[mark.line] = lines[mark.line][:mark.start] + value + lines[mark.line][mark.stop:]
        result = ('\n'.join(edits) + '\n').encode('utf-8')
        after = self.parse(result, config)
        assert tuple((item.key, item.source) for item in after.units) == tuple(
            (item.key, translations.get(item.key, item.source)) for item in checked.units)
        return result
