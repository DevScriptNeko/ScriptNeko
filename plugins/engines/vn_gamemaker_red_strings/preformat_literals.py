# SPDX-License-Identifier: GPL-3.0-only
"""Native preformat literal text around immutable GameMaker dialogue tokens.

Commands are never evaluated. NAME supplies an explicit speaker only inside
the same CLEAR/CONTINUE-delimited message window; no persistent state is guessed.
"""
from dataclasses import dataclass
import re
import unicodedata
from scriptneko.sdk import Document, Unit, FormatError
from .native_safety import configuration, mapping, same

FORMAT = 'vn_gamemaker_red_strings:preformat-literal-runs'
VARIANT = 'red-strings-preformat-native-literal-runs-v1'
MAX_BYTES = 512 * 1024
MAX_UNITS = 50000
RESERVED = frozenset('[]%\\{}<>#¬&_+/@$|^~')
TOKEN = re.compile(r'//[^\r\n]*|\[[^\]\r\n]{0,8192}\]|%[A-Za-z0-9_.-]{1,120}%|\{[^{}\r\n]{0,512}\}|\$[A-Za-z0-9_]+|@[A-Za-z_][A-Za-z0-9_]*|\r\n|[\r\n\t\[\]%\\{}<>#¬&_+/@$|^~]')


def fail(code, message):
    raise FormatError(code, message)


def plain(value):
    return (type(value) is str and 0 < len(value) <= 65536 and bool(value.strip())
            and not any(c in RESERVED or ord(c) > 0xffff or unicodedata.category(c) in ('Cc', 'Cf', 'Cs', 'Zl', 'Zp') for c in value))


@dataclass(frozen=True)
class Span:
    start: int
    end: int


def native_text(raw):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES or raw.startswith(b'\xef\xbb\xbf'):
        fail('variant', 'Expected the reviewed bounded BOM-free preformat text')
    try:
        text = raw.decode('utf8', 'strict')
    except UnicodeError as error:
        raise FormatError('encoding', 'Native preformat text must be UTF-8') from error
    if '\0' in text:
        fail('variant', 'A NUL-terminated native text variant is not admitted')
    return text


def parse(raw):
    text = native_text(raw)
    units, spans, position, actor = [], [], 0, None
    tokens = tuple(TOKEN.finditer(text))
    for ordinal, token in enumerate((*tokens, None)):
        end = len(text) if token is None else token.start()
        value = text[position:end]
        leading = len(value) - len(value.lstrip())
        trailing = len(value.rstrip())
        if leading < trailing:
            value = value[leading:trailing]
            if not plain(value):
                fail('variant', 'Unknown control or scalar in native preformat prose')
            if len(units) >= MAX_UNITS:
                fail('limit', 'Native literal count exceeds its separate bound')
            units.append(Unit(f'literal-{ordinal:05d}', value, speaker=actor, order=len(units)))
            spans.append(Span(position + leading, position + trailing))
        if token is None:
            break
        native = token.group()
        if native.startswith('[NAME:'):
            name = native[6:-1]
            actor = name if (0 < len(name) <= 256 and not any(c in RESERVED or unicodedata.category(c).startswith('C') for c in name)) else None
        elif native in ('[CLEAR]', '[CONTINUE]', '[END]'):
            actor = None
        position = token.end()
    return Document(FORMAT, raw, tuple(units), tuple(spans))


def template(document):
    text = native_text(document.raw)
    parts, position = [], 0
    for span in document.state:
        parts.append(text[position:span.start])
        position = span.end
    parts.append(text[position:])
    return tuple(parts), tuple((u.key, u.speaker) for u in document.units)


class PreformatLiterals:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    @staticmethod
    def validate_config(config):
        try:
            safe = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Unstable native preformat configuration') from error
        if dict(safe) != {'variant': VARIANT}:
            fail('config', 'Select the reviewed native preformat literal variant')

    def parse(self, raw, config):
        self.validate_config(config)
        return parse(raw)

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document:
            fail('snapshot', 'Expected the original native preformat document')
        original = parse(document.raw)
        if not same(document, original):
            fail('snapshot', 'Native preformat snapshot changed')
        try:
            changes = mapping(translations, MAX_UNITS)
        except ValueError as error:
            raise FormatError('mapping', 'Unstable native preformat targets') from error
        if not same(document, original):
            fail('snapshot', 'Native preformat changed during caller callbacks')
        known = {u.key for u in original.units}
        if any(k not in known or not plain(v) or v != v.strip() for k, v in changes.items()):
            fail('literal', 'Only known native prose without new controls may be edited')
        text = native_text(original.raw)
        parts, position = [], 0
        for unit, span in zip(original.units, original.state, strict=True):
            parts.extend((text[position:span.start], changes.get(unit.key, unit.source)))
            position = span.end
        output = ''.join((*parts, text[position:])).encode('utf8')
        if len(output) > MAX_BYTES:
            fail('limit', 'Edited preformat text exceeds its native byte budget')
        fresh = parse(output)
        if template(fresh) != template(original) or [(u.key, u.source, u.speaker) for u in fresh.units] != [(u.key, changes.get(u.key, u.source), u.speaker) for u in original.units]:
            fail('metadata', 'Native edits changed tokens or explicit author associations')
        if not same(document, original):
            fail('snapshot', 'Native preformat changed before native write closure')
        return output
