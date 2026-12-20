"""Independent clear Steam SCRIPT literal projection with fixed byte positions.

This deliberately does not relocate bytecode or interpret inline controls.
Facts/provenance: docs/development/game-plugin-rewrite/
SUMMER_POCKETS_INNER_SOURCE_FACTS.md. No upstream implementation is included.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields, is_dataclass
from hashlib import sha256
import struct
import unicodedata

from scriptneko.sdk import Cancellation, Diagnostic, Document, FormatError, Unit

VARIANT = 'luca-script-steam-literals-fixed-v1'
MAX_BYTES, MAX_RECORDS, MAX_UNITS = 16 * 1024**2, 100000, 100000
_TEXT_OPS = {29, 36, 40, 43, 126}
_RESERVED = frozenset('$\\{}[]<>%')


def _fail(code, message, location=''):
    raise FormatError(code, message, location)


def _same(left, right):
    """Private/public fields and exact types matter, including compare=False."""
    if type(left) is not type(right):
        return False
    if is_dataclass(left):
        return all(_same(getattr(left, field.name), getattr(right, field.name)) for field in fields(left))
    if isinstance(left, tuple):
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    return left == right


def _literal(text):
    # This is an admission rule, not a guessed grammar. A marker-containing
    # source is projected with a diagnostic but cannot be changed at all.
    return not any(char in _RESERVED or unicodedata.category(char).startswith('C') for char in text)


@dataclass(frozen=True)
class _Field:
    key: str
    start: int
    end: int
    encoding: str
    text: str


@dataclass(frozen=True)
class _Snapshot:
    digest: str
    language: str
    record_count: int
    spans: tuple


def _read_string(raw, position, stop, encoding, language):
    if position + 2 > stop:
        _fail('string_layout', 'SCRIPT string length exceeds its record')
    count = struct.unpack_from('<H', raw, position)[0]
    start = position + 2
    size = (count * 2 if encoding == 'utf-16-le' else 65536 - count) if count else 0
    terminator = 2 if encoding == 'utf-16-le' else 1
    end = start + size
    if end + (terminator if count else 0) > stop:
        _fail('string_layout', 'SCRIPT string data exceeds its record')
    if count:
        if raw[end:end + terminator] != bytes(terminator):
            _fail('string_layout', 'SCRIPT string terminator does not match its declared length')
        following = end + terminator
    else:
        # The author source explicitly admits both representations of a
        # zero length. Preserve the original bytes; empty fields are not edits.
        following = end + terminator if end + terminator <= stop and raw[end:end + terminator] == bytes(terminator) else end
    try:
        text = raw[start:end].decode(encoding, 'strict')
    except UnicodeError:
        raise FormatError('string_layout', 'SCRIPT string requires strict native Unicode') from None
    if '\0' in text:
        _fail('string_layout', 'SCRIPT literal contains an internal NUL')
    return following, (language, start, end, encoding, text)


def _record_fields(raw, start, stop, opcode):
    result = []
    position = start + {36: 2, 40: 8, 43: 3, 126: 4}.get(opcode, 0)
    if position > stop:
        _fail('string_layout', 'SCRIPT text parameters exceed their record')
    if opcode == 29:
        position, _filename = _read_string(raw, position, stop, 'utf-8', 'filename')
        position += 2
        if position > stop:
            _fail('string_layout', 'SCRIPT variable parameters exceed their record')
        if stop - position <= 6:
            return ()
    position, first = _read_string(raw, position, stop, 'utf-16-le', 'shared' if opcode == 126 else 'jp')
    result.append(first)
    if opcode == 126 or opcode in (36, 40) and not first[-1]:
        return tuple(result)
    position, second = _read_string(raw, position, stop, 'utf-8' if opcode == 36 else 'utf-16-le', 'en')
    result.append(second)
    if opcode == 43 and stop - position <= 1:
        # The author explicitly notes a two-string exception but describes
        # different language roles in its comment. Its mapping is unqualified;
        # do not silently present a possible CN value as EN.
        _fail('string_layout', 'Two-field SCRIPT log language mapping is unqualified')
    _position, third = _read_string(raw, position, stop, 'utf-16-le', 'cn')
    result.append(third)
    # Remaining parameters and alignment remain opaque, at their exact native
    # positions. No command, reference, speaker or control semantics are guessed.
    return tuple(result)


class LucaScript:
    api_version = 1
    format_id = 'vn_luca:script'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'language'}
                or type(config['variant']) is not str or config['variant'] != VARIANT
                or type(config['language']) is not str or config['language'] not in ('jp', 'en', 'cn')):
            _fail('config', 'Select the explicit Steam fixed-position SCRIPT variant and jp/en/cn language')

    def parse(self, raw, config):
        self.validate_config(config)
        self.cancellation.check()
        if type(raw) is not bytes or not 4 <= len(raw) <= MAX_BYTES:
            _fail('limit', 'SCRIPT requires native bytes from 4 bytes to 16 MiB')
        position, ordinal = 0, 0
        units, spans, diagnostics = [], [], []
        while position < len(raw):
            self.cancellation.check()
            if ordinal >= MAX_RECORDS or position + 4 > len(raw):
                _fail('record_layout', 'SCRIPT record count or header boundary is invalid')
            length, opcode, flag = struct.unpack_from('<HBB', raw, position)
            stop = position + length
            following = stop + (length & 1)
            fixed = {0: 0, 1: 2, 3: 4}.get(flag)
            if (length < 4 or following > len(raw) or fixed is None or length < 4 + fixed or opcode >= 140):
                _fail('variant', 'Input is not the qualified clear Steam SCRIPT record variant')
            location = f'record-{ordinal:06d}/op-{opcode:03d}'
            if opcode in _TEXT_OPS:
                try:
                    extracted = _record_fields(raw, position + 4 + fixed, stop, opcode)
                except FormatError:
                    extracted = ()
                    diagnostics.append(Diagnostic('unsupported_text_layout', 'Text record retained with an unqualified field layout', location, 'warning'))
                for language, start, end, encoding, text in extracted:
                    if language not in (config['language'], 'shared'):
                        continue
                    key = f'{location}/{language}'
                    spans.append(_Field(key, start, end, encoding, text))
                    if text:
                        if len(units) >= MAX_UNITS:
                            _fail('limit', 'SCRIPT exceeds 100000 selected text fields')
                        units.append(Unit(key=key, source=text, order=ordinal))
                        if not _literal(text):
                            diagnostics.append(Diagnostic('unsupported_control', 'Field is readable but remains unchanged until its inline control grammar is qualified', key, 'warning'))
                    else:
                        diagnostics.append(Diagnostic('empty_field', 'Native empty text field retained without an editable unit', key, 'info'))
            position, ordinal = following, ordinal + 1
        state = _Snapshot(sha256(raw).hexdigest(), config['language'], ordinal, tuple(spans))
        return Document(self.format_id, raw, tuple(units), state, tuple(diagnostics))

    def render(self, document, translations, config):
        self.validate_config(config)
        self.cancellation.check()
        if type(document) is not Document or type(document.raw) is not bytes:
            _fail('snapshot', 'SCRIPT requires its native document snapshot')
        checked = self.parse(document.raw, config)
        if not _same(document, checked) or not isinstance(translations, Mapping):
            _fail('snapshot', 'SCRIPT snapshot, fields or selected language changed')
        known = {unit.key: unit.source for unit in checked.units}
        if any(type(key) is not str or key not in known for key in translations):
            _fail('unknown_key', 'SCRIPT translation does not name a selected native text field')
        changed = []
        for span in checked.state.spans:
            self.cancellation.check()
            if span.key not in translations:
                continue
            target = translations[span.key]
            if type(target) is not str:
                _fail('text', 'SCRIPT translations must be text', span.key)
            if target == span.text:
                continue
            if len(target) > 65535:
                _fail('limit', 'SCRIPT translated literal exceeds its native record budget', span.key)
            if not _literal(span.text) or not _literal(target):
                _fail('unsupported_control', 'SCRIPT cannot change or introduce unqualified inline controls', span.key)
            try:
                encoded = target.encode(span.encoding, 'strict')
            except UnicodeError:
                raise FormatError('encoding', 'SCRIPT translations require strict native Unicode', span.key) from None
            if len(encoded) != span.end - span.start:
                _fail('relocation_required', 'SCRIPT target must retain its encoded byte length; growing, shrinking and empty targets require qualified cross-file relocation', span.key)
            changed.append((span.start, span.end, encoded))
        if not changed:
            return document.raw
        result = bytearray(document.raw)
        for start, end, encoded in changed:
            self.cancellation.check()
            result[start:end] = encoded
        output = bytes(result)
        reparsed = self.parse(output, config)
        expected = tuple((unit.key, translations.get(unit.key, unit.source)) for unit in checked.units)
        if tuple((unit.key, unit.source) for unit in reparsed.units) != expected:
            _fail('structure', 'SCRIPT translation changed its native field projection')
        return output
