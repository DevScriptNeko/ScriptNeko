"""Exact Oxenfree English DialogPackage translations.

SPDX-License-Identifier: GPL-3.0-only
"""
from dataclasses import dataclass
import re
from struct import pack, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

from .death_mark_ii import packed, string
from .freeze import configuration, mapping
from .snapshot import same

FORMAT = 'vn_unity_container:oxenfree-dialogue'
VARIANT = 'oxenfree-unity6-dialogpackage-en-v1'
SCRIPT = 5681722037313810084
ENGLISH = 10
MAX_BYTES = 12 * 1024**2
MAX_ROWS = 20000
CONTROLS = re.compile(r'<[^<>\r\n]*>|\{[^{}\r\n]*\}|\[[^\[\]\r\n]*\]|[<>\[\]{}\r\n\t]')


def fail(code, message):
    raise FormatError(code, message)


@dataclass(frozen=True)
class Span:
    start: int
    end: int


def number(raw, offset, limit):
    if offset + 4 > len(raw):
        fail('bounds', 'Truncated Oxenfree native count')
    value, = unpack_from('<I', raw, offset)
    if value > limit:
        fail('limit', 'Oxenfree native count exceeds its budget')
    return value


def parse(raw, selected_language=ENGLISH, format_id=FORMAT):
    if (type(raw) is not bytes or not 40 <= len(raw) <= MAX_BYTES
            or unpack_from('<12xiiq', raw) != (1, 0, SCRIPT) or any(raw[:12])):
        fail('variant', 'Expected the exact Oxenfree DialogPackage object')
    name, offset = string(raw, 28, 256)
    if not name or not name.isprintable():
        fail('metadata', 'Invalid native Oxenfree package name')
    count = number(raw, offset, MAX_ROWS)
    offset += 4
    units, spans, seen = [], [], set()
    for _ in range(count):
        key, offset = string(raw, offset, 512)
        speaker, offset = string(raw, offset, 256)
        if (not key or key in seen or not key.replace('\n', '').isprintable()
                or (speaker and not speaker.isprintable())):
            fail('metadata', 'Native Oxenfree dialogue identity is invalid')
        seen.add(key)
        translations = number(raw, offset, 64)
        offset += 4
        languages = set()
        for _ in range(translations):
            language = number(raw, offset, 64)
            if language in languages:
                fail('metadata', 'Native Oxenfree translation slot is duplicated')
            languages.add(language)
            start = offset + 4
            text, end = string(raw, start, 262144)
            _, offset = string(raw, end, 4096)
            offset += 16  # Original volume and audio reference, retained verbatim.
            if offset > len(raw):
                fail('bounds', 'Truncated native Oxenfree audio reference')
            if language == selected_language and text.strip():
                public_key = key.replace('%', '%25').replace('\n', '%0A')
                units.append(Unit(public_key, text, speaker=speaker.strip() or None, order=len(units)))
                spans.append(Span(start, end))
    if offset != len(raw):
        fail('metadata', 'Unknown bytes remain in the native Oxenfree package')
    return Document(format_id, raw, tuple(units), tuple(spans))


def valid_edit(old, new):
    return (new == old or (bool(new.strip()) and '\0' not in new
            and CONTROLS.findall(old) == CONTROLS.findall(new)))


class OxenfreeDialogue:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Invalid Oxenfree dialogue configuration') from error
        if dict(value) != {'variant': VARIANT}:
            fail('config', 'Select the exact English Oxenfree DialogPackage variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return parse(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        try:
            changes = mapping(translations, MAX_ROWS)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid Oxenfree translation mapping') from error
        if type(document) is not Document:
            fail('snapshot', 'Expected original Oxenfree dialogue document')
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            fail('snapshot', 'Native Oxenfree dialogue document changed')
        known = {unit.key: unit.source for unit in baseline.units}
        if any(key not in known or not valid_edit(known[key], value) for key, value in changes.items()):
            fail('literal', 'Oxenfree edits must retain native text controls and line breaks')
        parts, cursor, size = [], 0, len(baseline.raw)
        for unit, span in zip(baseline.units, baseline.state, strict=True):
            target = changes.get(unit.key, unit.source)
            if target == unit.source:
                continue
            try:
                value = packed(target)
            except UnicodeError as error:
                raise FormatError('encoding', 'Edited Oxenfree text must be UTF-8') from error
            size += len(value) - (span.end - span.start)
            if size > MAX_BYTES or len(value) > 262148:
                fail('limit', 'Edited Oxenfree dialogue exceeds its byte budget')
            parts.extend((baseline.raw[cursor:span.start], value))
            cursor = span.end
        if not parts:
            return baseline.raw
        result = b''.join((*parts, baseline.raw[cursor:]))
        fresh = self.parse(result, config)
        if [(u.key, u.source, u.speaker) for u in fresh.units] != [
            (u.key, changes.get(u.key, u.source), u.speaker) for u in baseline.units
        ]:
            fail('metadata', 'Oxenfree write changed dialogue identity or character')
        return result
