# SPDX-License-Identifier: GPL-3.0-only
"""Plain rendered STRG text; deliberately distinct from UTE command syntax.

Used only with IDs whose complete CODE use set has a reviewed display sink.
Slash pairs, at signs and brackets are visible characters in this format.
Existing GameMaker hash/newline layout separators remain byte exact.
"""
from dataclasses import dataclass
import re
import unicodedata
from scriptneko.sdk import Document, Unit, FormatError
from .native_safety import configuration, mapping, same

FORMAT = 'vn_gamemaker_red_strings:strg-display-literal-runs'
VARIANT = 'red-strings-native-strg-plain-display-literals-v1'
MAX_BYTES = 1024 * 1024
SEPARATOR = re.compile(r'\r\n|[#\r\n\t]')


def fail(code, message):
    raise FormatError(code, message)


def prose(value):
    return (type(value) is str and 0 < len(value) <= 65536 and bool(value.strip())
            and not any(c == '#' or ord(c) > 0xffff or unicodedata.category(c) in ('Cc','Cf','Cs','Zl','Zp') for c in value))


@dataclass(frozen=True)
class State:
    text: str
    spans: tuple


class StrgDisplayLiterals:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        try:
            value = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Unstable STRG display configuration') from error
        if value != {'variant': VARIANT}:
            fail('config', 'Select the reviewed native plain-display literal variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES or raw.startswith(b'\xef\xbb\xbf'):
            fail('limit', 'Expected bounded BOM-free native display UTF-8')
        try:
            text = raw.decode('utf8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Native display text must be strict UTF-8') from error
        units, spans, position = [], [], 0
        for ordinal, token in enumerate((*SEPARATOR.finditer(text), None)):
            end = len(text) if token is None else token.start(); value = text[position:end]
            leading = len(value) - len(value.lstrip()); trailing = len(value.rstrip())
            if leading < trailing:
                source = value[leading:trailing]
                if not prose(source):
                    fail('variant', 'Unqualified control or scalar in native display text')
                units.append(Unit(f'literal-{ordinal:05d}', source, order=len(units)))
                spans.append((position + leading, position + trailing))
            if token is None:
                break
            position = token.end()
        return Document(FORMAT, raw, tuple(units), State(text, tuple(spans)))

    @staticmethod
    def template(document):
        result, position = [], 0
        for start, end in document.state.spans:
            result.append(document.state.text[position:start]); position = end
        result.append(document.state.text[position:])
        return tuple(result), tuple(u.key for u in document.units)

    def render(self, document, replacements, config):
        if type(document) is not Document:
            fail('snapshot', 'Expected the original native STRG display snapshot')
        before = self.parse(document.raw, config)
        if not same(document, before):
            fail('snapshot', 'Native STRG display snapshot changed')
        try:
            changes = mapping(replacements, 50000)
        except ValueError as error:
            raise FormatError('mapping', 'Unstable native display replacement mapping') from error
        known = {u.key for u in before.units}
        if (not same(document, before) or set(changes) - known
                or any(not prose(v) or v != v.strip() for v in changes.values())):
            fail('literal', 'Only known display prose without new layout controls may be edited')
        parts, position = [], 0
        for unit, (start, end) in zip(before.units, before.state.spans, strict=True):
            parts.extend((before.state.text[position:start], changes.get(unit.key, unit.source))); position = end
        result = ''.join((*parts, before.state.text[position:])).encode('utf8'); after = self.parse(result, config)
        if (self.template(after) != self.template(before)
                or tuple((u.key,u.source) for u in after.units) != tuple((u.key,changes.get(u.key,u.source)) for u in before.units)
                or not same(document, before)):
            fail('metadata', 'Native display replacement changed immutable layout')
        return result
