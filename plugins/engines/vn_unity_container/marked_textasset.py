# SPDX-License-Identifier: GPL-3.0-only
"""Observed marker-semicolon literal suffixes; every other byte stays opaque.

No general KAG interpretation, route/language inference or expression evaluation.
Marker families are recipe data. Native TextAsset path/name and script controls
are retained exactly; only explicitly selected physical-line suffixes are units.
"""
from collections.abc import Mapping
from dataclasses import dataclass, fields
import re

from scriptneko.sdk import Document, FormatError, Unit
from .freeze import configuration as capture_configuration, mapping as capture_mapping
from .snapshot import same
from .textasset_v15 import NativeScript, decode, encode, MAX_OBJECT, MAX_SCRIPT

VARIANT = 'textasset-v15-aligned-path-marker-semicolon-utf8-v1'
MAX_UNITS, MAX_LINES, MAX_TEXT, MAX_TOKENS = 10000, 100000, 65536, 100000
PERCENT = re.compile(r'%(?:\d{1,16}\$)?[-+#0 ]{0,8}(?:\d{1,16}|\*)?(?:\.(?:\d{1,16}|\*))?[hlL]?[diouxXeEfFgGcs%]')
IDENT = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')


def fail(code, message): raise FormatError(code, message)


def configuration(config):
    try: config = capture_configuration(config)
    except ValueError as error: raise FormatError('config', 'Marked TextAsset configuration cannot be captured') from error
    if (not isinstance(config, Mapping) or set(config) != {'variant', 'unity_version', 'marker_prefixes'}
            or type(config['variant']) is not str or config['variant'] != VARIANT
            or type(config['unity_version']) is not str or config['unity_version'] != '5.3.4f1'
            or type(config['marker_prefixes']) is not tuple or not 1 <= len(config['marker_prefixes']) <= 16
            or any(type(value) is not str or not 1 <= len(value) <= 32 or IDENT.fullmatch(value) is None
                for value in config['marker_prefixes']) or len(set(config['marker_prefixes'])) != len(config['marker_prefixes'])):
        fail('config', 'Pin exact5.3.4f1 native fields and explicit unique marker families')
    return config


def controls(text):
    result, pos = [], 0
    while pos < len(text):
        char = text[pos]
        if char in '[{<':
            end_char = {'[': ']', '{': '}', '<': '>'}[char]
            end = text.find(end_char, pos + 1, min(len(text), pos + 4097))
            if end < 0 or any(c in text[pos + 1:end] for c in char + '\r\n'):
                fail('controls', 'Unbalanced or overlong inline control remains opaque')
            result.append(text[pos:end + 1]); pos = end + 1
        elif char in ']}>' :
            fail('controls', 'Unmatched inline control delimiter remains opaque')
        elif char == '\\':
            end = min(len(text), pos + 2); result.append(text[pos:end]); pos = end
        elif char == '$' and (matched := IDENT.match(text, pos + 1)):
            if matched.end() - pos > 4097: fail('controls', 'Overlong inline variable remains opaque')
            result.append(text[pos:matched.end()]); pos = matched.end()
        elif char == '%':
            matched = PERCENT.match(text, pos)
            # No unknown percent prefix can fall through to a lone '%' and
            # release the rest of a possible control as editable prose. A bare
            # percent is admitted only at the very end of the physical suffix.
            if not matched and pos + 1 < len(text):
                fail('controls', 'Unknown or overlong percent control remains opaque')
            end = matched.end() if matched else pos + 1
            if matched and end < len(text) and text[end].isascii() and (text[end].isalnum() or text[end] == '_'):
                fail('controls', 'Ambiguous percent identifier continuation remains opaque')
            result.append(text[pos:end]); pos = end
        elif char in ';\t':
            result.append(char); pos += 1
        else: pos += 1
        if len(result) > MAX_TOKENS: fail('limit', 'Marked TextAsset control budget exceeded')
    return tuple(result)


@dataclass(frozen=True)
class Span:
    key: str
    line: int
    start: int
    end: int
    marker: str
    controls: tuple


@dataclass(frozen=True)
class Snapshot:
    native: NativeScript
    spans: tuple
    excluded_marker_lines: int


def instance(value, kind):
    if type(value) is not kind:
        fail('snapshot', 'Marked TextAsset typed instance kind changed')
    raw = object.__getattribute__(value, '__dict__')
    names = tuple(field.name for field in fields(kind))
    if type(raw) is not dict or len(raw) != len(names) or any(type(key) is not str for key in raw) or set(raw) != set(names):
        fail('snapshot', 'Marked TextAsset typed instance fields changed')
    return tuple(raw[name] for name in names)


def capture(document):
    fmt, raw, units, state, diagnostics, api = instance(document, Document)
    native, spans, excluded = instance(state, Snapshot)
    prefix, bom, text, suffix = instance(native, NativeScript)
    if (type(fmt) is not str or fmt != MarkedTextAsset.format_id or type(raw) is not bytes or len(raw) > MAX_OBJECT
            or type(api) is not int or api != 1 or type(diagnostics) is not tuple or diagnostics
            or type(units) is not tuple or len(units) > MAX_UNITS or type(spans) is not tuple or len(spans) != len(units)
            or type(excluded) is not int or not 0 <= excluded <= MAX_LINES
            or type(prefix) is not bytes or len(prefix) > 4100 or type(bom) is not bytes or bom not in (b'', b'\xef\xbb\xbf')
            or type(text) is not str or len(text) > MAX_SCRIPT or type(suffix) is not bytes or suffix != bytes(4)):
        fail('snapshot', 'Marked TextAsset graph exceeds its closed shape')
    copied_units, copied_spans, source_characters, token_count, token_characters = [], [], 0, 0, 0
    for unit, span in zip(units, spans, strict=True):
        key, source, target, speaker, gender, order = instance(unit, Unit)
        span_values = instance(span, Span)
        skey, line, begin, end, marker, tokens = span_values
        if (type(key) is not str or len(key) > 40 or type(skey) is not str or key != skey or type(source) is not str or len(source) > MAX_TEXT
                or target is not None or speaker is not None or type(gender) is not str or gender != 'unknown'
                or type(order) is not int or order != len(copied_units) or type(line) is not int or not 1 <= line <= MAX_LINES
                or type(begin) is not int or type(end) is not int or not 0 <= begin <= end <= len(text)
                or type(marker) is not str or len(marker) > 514 or type(tokens) is not tuple or len(tokens) > MAX_TOKENS
                or any(type(token) is not str or len(token) > 4097 for token in tokens)):
            fail('snapshot', 'Marked TextAsset unit/span fields changed')
        source_characters += len(source); token_count += len(tokens)
        token_characters += sum(len(token) for token in tokens)
        if source_characters > MAX_SCRIPT or token_count > MAX_TOKENS or token_characters > MAX_SCRIPT:
            fail('snapshot', 'Marked TextAsset aggregate unit/control graph exceeds its bound')
        copied_units.append(Unit(key, source, target, speaker, gender, order))
        copied_spans.append(Span(*span_values))
    return Document(fmt, raw, tuple(copied_units), Snapshot(NativeScript(prefix, bom, text, suffix), tuple(copied_spans), excluded), diagnostics, api)


def unchanged(original, captured):
    if not same(capture(original), captured):
        fail('snapshot', 'Caller marked TextAsset document changed during operation callbacks')


class MarkedTextAsset:
    api_version = 1
    format_id = 'vn_unity_container:marked-textasset'
    version = '1.0.0'
    _controls = staticmethod(controls)

    def parse(self, raw, config):
        config = configuration(config); native = decode(raw)
        spans, units, offset, excluded, token_total = [], [], 0, 0, 0
        for number, physical in enumerate(native.text.splitlines(keepends=True), 1):
            if number > MAX_LINES: fail('limit', 'Marked TextAsset exceeds its physical-line budget')
            content = physical.rstrip('\r\n'); left = len(content) - len(content.lstrip(' \t'))
            close = content.find('};', left + 1) if content[left:left + 1] == '{' else -1
            if close > left and close - left <= 513:
                marker = content[left:close + 1]
                family = marker[1:].split(':', 1)[0]
                if family in config['marker_prefixes'] and '{' not in marker[1:] and '}' not in marker[1:-1]:
                    value = content[close + 2:]
                    if value.strip() and len(value) <= MAX_TEXT:
                        try: tokens = self._controls(value)
                        except FormatError as error:
                            if error.diagnostic.code != 'controls': raise
                            excluded += 1
                        else:
                            if len(units) >= MAX_UNITS: fail('limit', 'Marked TextAsset exceeds its unit budget')
                            token_total += len(tokens)
                            if token_total > MAX_TOKENS: fail('limit', 'Marked TextAsset aggregate control budget exceeded')
                            key = f'marker-line-{number:06d}'
                            units.append(Unit(key, value, order=len(units)))
                            spans.append(Span(key, number, offset + close + 2, offset + len(content), marker, tokens))
                    else: excluded += 1
            offset += len(physical)
        return Document(self.format_id, raw, tuple(units), Snapshot(native, tuple(spans), excluded))

    def render(self, document, translations, config):
        private = capture(document)
        config = configuration(config)
        unchanged(document, private)
        try: targets = capture_mapping(translations, MAX_UNITS)
        except ValueError as error: raise FormatError('mapping', 'Marked TextAsset targets cannot be captured') from error
        unchanged(document, private)
        baseline = self.parse(private.raw, config)
        if not same(private, baseline): fail('snapshot', 'Marked TextAsset document differs from its fresh native parse')
        known = {unit.key: unit.source for unit in baseline.units}; total = 0
        for key, value in targets.items():
            if type(key) is not str or key not in known: fail('unknown_key', 'Unknown marked physical-line key')
            if type(value) is not str or not value.strip() or len(value) > MAX_TEXT:
                fail('literal', 'Marked targets must be nonempty bounded Unicode strings')
            if any(ord(char) < 32 and char != '\t' for char in value) or any(char in value for char in '\ufeff\x85\u2028\u2029'):
                fail('controls', 'Marked targets cannot add line endings or binary controls')
            if self._controls(value) != self._controls(known[key]): fail('controls', 'Marked targets retain ordered inline controls exactly')
            try: size = len(value.encode('utf-8', 'strict'))
            except UnicodeError as error: raise FormatError('literal', 'Marked target is not valid Unicode') from error
            total += size
            if total > MAX_SCRIPT: fail('limit', 'Marked aggregate target bytes exceed one MiB')
        pieces, cursor = [], 0
        for span in baseline.state.spans:
            pieces.append(baseline.state.native.text[cursor:span.start])
            pieces.append(targets.get(span.key, known[span.key])); cursor = span.end
        pieces.append(baseline.state.native.text[cursor:])
        text = ''.join(pieces)
        if text == baseline.state.native.text:
            unchanged(document, private)
            return baseline.raw
        output = encode(baseline.state.native, text); fresh = self.parse(output, config)
        expected = [(unit.key, targets.get(unit.key, unit.source)) for unit in baseline.units]
        if [(unit.key, unit.source) for unit in fresh.units] != expected:
            fail('literal', 'Marked edit changed its stable physical-line projection')
        if (fresh.state.native.prefix != baseline.state.native.prefix or fresh.state.native.suffix != baseline.state.native.suffix
                or [span.marker for span in fresh.state.spans] != [span.marker for span in baseline.state.spans]):
            fail('native_fields', 'Marked edit changed opaque native names, paths or marker headers')
        unchanged(document, private)
        return output
