# SPDX-License-Identifier: GPL-3.0-only
"""Localized Eliza correspondence; preserve native lines and inline directives."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from scriptneko.sdk import Document, FormatError, Unit

ID = 'vn_zachtronics_text:eliza-correspondence'
CONFIG = {'variant': 'eliza-utf8-correspondence-v1'}
MAX_BYTES = 128 * 1024
MAX_LINE = 16384
LINES = re.compile(r'[^\r\n]+')
CHAT_PREFIX = re.compile(r'^[01]:[ \t]*')
DIRECTIVE = re.compile(r'\{[A-Za-z0-9_-]+\}')
CONTROLS = re.compile(r'https?://[^\s]+|\{[^{}\r\n]+\}|[{}*_]|\\[A-Za-z]')


def fail(code, message):
    raise FormatError(code, message)


def text_is_safe(value):
    return (type(value) is str and 0 < len(value) <= MAX_LINE and value.strip()
            and not any(ord(c) < 32 or c in '\x7f\ufeff\u2028\u2029' for c in value))


@dataclass(frozen=True)
class Span:
    begin: int
    end: int


class ElizaCorrespondence:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the explicit UTF-8 Eliza correspondence representation')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
            fail('limit', 'Eliza correspondence exceeds its native byte bound')
        try:
            text = raw.decode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Eliza correspondence requires UTF-8') from error
        if '\r' in text.replace('\r\n', '') or '\0' in text:
            fail('layout', 'Eliza correspondence has an unsupported line ending or terminator')
        lines = tuple(LINES.finditer(text))
        chat = bool(lines) and all(CHAT_PREFIX.match(line[0]) for line in lines)
        units, spans = [], []
        for i, match in enumerate(lines):
            line = match[0]
            prefix = CHAT_PREFIX.match(line).end() if chat else 0
            body = line[prefix:]
            clipped = body.strip()
            if not clipped or DIRECTIVE.fullmatch(clipped):
                continue
            if not text_is_safe(clipped):
                fail('layout', 'Eliza correspondence line exceeds its native text bounds')
            start = match.start() + prefix + len(body) - len(body.lstrip())
            end = match.start() + prefix + len(body.rstrip())
            units.append(Unit(f'line-{i:04d}', clipped, order=len(units)))
            spans.append(Span(start, end))
        return Document(ID, raw, tuple(units), (text, tuple(spans)))

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'Eliza correspondence rebuild requires its original snapshot')
        baseline = self.parse(document.raw, config)
        if baseline != document or baseline.state != document.state:
            fail('snapshot', 'Eliza correspondence source snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {unit.key for unit in baseline.units}:
            fail('key', 'Eliza correspondence target references an unknown line')
        text, spans = baseline.state
        fragments, cursor = [], 0
        for unit, span in zip(baseline.units, spans, strict=True):
            target = changes.get(unit.key, unit.source)
            if (not text_is_safe(target) or target.strip() != target
                    or CONTROLS.findall(target) != CONTROLS.findall(unit.source)):
                fail('literal', 'Eliza correspondence target must retain native inline directives')
            fragments.extend((text[cursor:span.begin], target))
            cursor = span.end
        fragments.append(text[cursor:])
        try:
            output = ''.join(fragments).encode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Eliza correspondence target is not valid UTF-8') from error
        fresh = self.parse(output, config)
        expected = [(u.key, changes.get(u.key, u.source)) for u in baseline.units]
        if [(u.key, u.source) for u in fresh.units] != expected:
            fail('verify', 'Eliza correspondence rebuild changed native text boundaries')
        return output
