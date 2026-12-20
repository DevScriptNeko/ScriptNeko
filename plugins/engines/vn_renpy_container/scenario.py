"""Own narrow, source-only RPY literal editor; never compiles or runs Ren'Py.

Only explicit script contexts and configured simple character identifiers are
eligible. Unknown blocks and multiline logical statements remain opaque.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Cancellation, Diagnostic, Document, FormatError, Unit

VARIANT = 'rpy-8.0.3-source-literals-v1'
MAX_BYTES, MAX_LITERAL, MAX_UNITS = 16 * 1024**2, 1024**2, 100000
MAX_LINES, MAX_DEPTH = 500000, 128
_NAME = r'[A-Za-z_][A-Za-z_0-9]*'
_RESERVED = set(('label translate menu python init screen style transform image define default '
                 'if elif else while return jump call scene show hide with voice play stop pause '
                 'pass window nvl old new extend').split())
_LABEL = re.compile(r'label ' + _NAME + r'(?:\.' + _NAME + r')?:\Z')
_TRANSLATE = re.compile(r'translate (' + _NAME + r'|None) (' + _NAME + r'):\Z')
_FLOW = re.compile(r'(?:if|elif|while) [^\r\n]+:\Z|else:\Z')
_INTERPOLATION = re.compile(_NAME + r'(?:\.' + _NAME + r')*(?:![a-z]+)?\Z')


def _fail(code, message):
    raise FormatError(code, message)


def _valid_text(text):
    return (not any(ord(char) < 32 and char not in '\n\t' for char in text)
            and not any(0xd800 <= ord(char) <= 0xdfff for char in text))


def _controls(text):
    """Retain raw lexical control tokens, without evaluating tags/expressions."""
    tokens, visible, position = [], [], 0
    while position < len(text):
        char = text[position]
        if char in '{[%':
            if text[position:position + 2] == char * 2:
                stop = position + 2
            elif char == '{':
                close = text.find('}', position + 1)
                if close < 0 or any(value in text[position + 1:close] for value in '{}\r\n'):
                    return None
                if not text[position + 1:close].strip():
                    return None
                stop = close + 1
            elif char == '[':
                close = text.find(']', position + 1)
                if close < 0 or _INTERPOLATION.fullmatch(text[position + 1:close]) is None:
                    return None
                stop = close + 1
            else:
                # Legacy percent substitution and its complete expression
                # grammar are outside this explicitly selected variant.
                return None
            tokens.append(text[position:stop])
            position = stop
        elif char in '}]〖〗':
            return None
        else:
            visible.append(char)
            position += 1
    return tuple(tokens), bool(''.join(visible).strip())


class _Lex:
    """Shield multiline strings/continuations, including in opaque blocks."""
    def __init__(self):
        self.quote, self.triple, self.brackets = None, False, []
        self.continued, self.broken = False, False

    def line(self, body):
        clean = not (self.quote or self.brackets or self.continued or self.broken)
        self.continued = False
        position, end, multiline = 0, len(body), False
        if self.broken:
            return False, body
        while position < len(body):
            char = body[position]
            if self.quote:
                if char == '\\':
                    if position + 1 == len(body):
                        self.continued = True
                    position += 2
                    continue
                closing = self.quote * (3 if self.triple else 1)
                if body.startswith(closing, position):
                    position += len(closing)
                    self.quote, self.triple = None, False
                    continue
            elif char == '#':
                end = position
                break
            elif char in '\"\'`':
                self.quote = char
                self.triple = body.startswith(char * 3, position)
                multiline |= self.triple
                position += 3 if self.triple else 1
                continue
            elif char in '([{':
                self.brackets.append(char)
                if len(self.brackets) > MAX_DEPTH:
                    _fail('limit', 'RPY logical expression nesting exceeds 128')
            elif char in ')]}':
                if not self.brackets or '([{'.index(self.brackets.pop()) != ')]}'.index(char):
                    self.broken = True
                    break
            elif char == '\\':
                # Only an actual terminal backslash is a continuation.
                self.continued = not body[position + 1:].strip(' ')
                if not self.continued:
                    self.broken = True
                    break
            position += 1
        if self.quote and not self.triple and not self.continued:
            self.broken = True
        return clean and not (self.quote or self.brackets or self.continued or self.broken or multiline), body[:end].rstrip(' ')


def _literal(code, start):
    """Single-line ordinary quotes, using the reviewed Ren'Py lexer facts."""
    if start >= len(code) or code[start] not in '\"\'' or code.startswith(code[start] * 3, start):
        return None
    quote, position = code[start], start + 1
    while position < len(code):
        char = code[position]
        if char == quote:
            stop = position + 1
            break
        if char == '\\':
            position += 1
        position += 1
    else:
        return None
    # The reviewed 8.0.3 branch collapses Unicode whitespace before escapes
    # (newer branches differ). Escaped Unicode/newlines are not collapsed.
    interior = re.sub(r'\s+', ' ', code[start + 1:stop - 1])
    position, characters = 0, []
    while position < len(interior):
        char = interior[position]
        if char == '\\':
            position += 1
            if position >= len(interior):
                return None
            escape = interior[position]
            if escape in '\\"\' ':
                characters.append(escape)
            elif escape == 'n':
                characters.append('\n')
            elif escape in '{[%':
                characters.append(escape * 2)
            elif escape == 'u':
                # The engine accepts 1..4 hex digits; require exactly four
                # unambiguous digits in this smaller variant.
                digits = interior[position + 1:position + 5]
                if len(digits) != 4 or re.fullmatch('[0-9a-fA-F]{4}', digits) is None:
                    return None
                characters.append(chr(int(digits, 16)))
                position += 4
            else:
                return None
        else:
            characters.append(char)
        position += 1
    return stop, ''.join(characters), quote


def _encode(text, quote):
    output = []
    for char in text:
        if char in ('\\', quote, ' '):
            output.append('\\' + char)
        elif char == '\n':
            output.append('\\n')
        elif char.isspace():
            output.append(f'\\u{ord(char):04x}')
        else:
            output.append(char)
    return ''.join(output).encode('utf-8')


@dataclass(frozen=True)
class _Span:
    key: str
    start: int
    stop: int
    quote: str
    controls: tuple


@dataclass(frozen=True)
class _Snapshot:
    digest: str
    characters: tuple
    spans: tuple


class RpySourceLiterals:
    api_version = 1
    format_id = 'vn_renpy_container:rpy'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'characters'}
                or config['variant'] != VARIANT or type(config['characters']) is not list
                or len(config['characters']) > 256
                or any(type(value) is not str or re.fullmatch(_NAME, value) is None
                       or value in _RESERVED for value in config['characters'])
                or len(set(config['characters'])) != len(config['characters'])):
            _fail('config', 'Select source-literals-v1 and an explicit unique simple character identifier list')

    def parse(self, raw, config):
        self.validate_config(config)
        self.cancellation.check()
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            _fail('limit', 'RPY plain source exceeds 16 MiB')
        bom = 3 if raw.startswith(b'\xef\xbb\xbf') else 0
        try:
            text = raw[bom:].decode('utf-8', 'strict')
        except UnicodeError:
            raise FormatError('encoding', 'RPY source requires already plain strict UTF-8') from None
        if not _valid_text(text.replace('\r\n', '\n')) or '\r' in text.replace('\r\n', ''):
            _fail('encoding', 'RPY source contains unsupported binary controls or bare CR')
        lines = text.splitlines(keepends=True)
        # Unicode line separators are not physical source lines in this subset.
        if len(lines) != text.count('\n') + int(bool(text) and not text.endswith('\n')) or len(lines) > MAX_LINES:
            _fail('limit', 'RPY requires at most 500000 physical LF/CRLF lines')
        units, spans, diagnostics = [], [], []
        stack, lex, offset, pending_old = [], _Lex(), bom, None
        characters = set(config['characters'])
        for number, line in enumerate(lines, 1):
            self.cancellation.check()
            body = line.removesuffix('\n').removesuffix('\r')
            line_size = len(line.encode('utf-8'))
            eligible, code = lex.line(body)
            stripped = code.lstrip(' ')
            indent = len(code) - len(stripped)
            if not stripped:
                offset += line_size
                continue
            if '\t' in code[:len(code) - len(code.lstrip())]:
                _fail('indentation', 'RPY tab indentation is outside this source-only subset')
            if eligible:
                while stack and indent <= stack[-1][0]:
                    stack.pop()
                    pending_old = None
            context = stack[-1][1] if stack else 'root'
            key, start, speaker, role = f'line-{number:06d}', None, None, 'say'
            candidate = None
            if eligible and context != 'opaque':
                header = None
                translate = _TRANSLATE.fullmatch(stripped) if indent == 0 else None
                if indent == 0 and _LABEL.fullmatch(stripped):
                    header = 'script'
                elif translate:
                    header = ('strings' if translate[2] == 'strings' else
                              'opaque' if translate[2] in _RESERVED else 'script')
                elif context == 'script' and stripped == 'menu:':
                    header = 'menu'
                elif context == 'script' and _FLOW.fullmatch(stripped):
                    header = 'script'
                elif context in {'script', 'menu', 'strings'}:
                    start = indent
                    if context == 'strings':
                        match = re.match(r'(old|new) +', stripped)
                        if match:
                            role = match[1]
                            start += len(match[0])
                        else:
                            start = None
                    elif context == 'script' and stripped[0] not in '\"\'':
                        match = re.match('(' + _NAME + r') +', stripped)
                        if match and match[1] in characters:
                            speaker = match[1]
                            start += len(match[0])
                        else:
                            start = None
                    if start is not None:
                        literal = _literal(code, start)
                        if literal:
                            stop, value, quote = literal
                            tail = code[stop:].strip(' ')
                            if context == 'menu' and tail == ':':
                                header, role = 'script', 'choice'
                                candidate = (start, stop, value, quote)
                            elif not tail:
                                candidate = (start, stop, value, quote)
                if header is None and candidate is None and stripped.endswith(':'):
                    header = 'opaque'
                if header:
                    if len(stack) >= MAX_DEPTH:
                        _fail('limit', 'RPY indentation nesting exceeds 128')
                    stack.append((indent, header))
            elif not eligible and context != 'opaque':
                # A multiline/unknown header owns its entire indented block.
                # A quote anywhere in its payload can never reactivate say.
                stack.append((indent, 'opaque'))
            if context == 'strings':
                if candidate and role == 'old':
                    pending_old = (indent, number)
                    candidate = None
                elif candidate and role == 'new' and pending_old and pending_old[0] == indent:
                    pending_old = None
                else:
                    pending_old, candidate = None, None
            else:
                pending_old = None
            if candidate:
                start, stop, value, quote = candidate
                controls = _controls(value)
                if not _valid_text(value) or controls is None or not controls[1]:
                    diagnostics.append(Diagnostic('opaque_literal', 'Unsupported, blank or control-only literal retained', key, 'info'))
                else:
                    if len(value.encode('utf-8')) > MAX_LITERAL:
                        _fail('limit', 'RPY source literal exceeds 1 MiB')
                    # Only the interior of this one ordinary quoted literal
                    # can change. Speaker, indentation, comments and colons do not.
                    begin = offset + len(code[:start + 1].encode('utf-8'))
                    end = offset + len(code[:stop - 1].encode('utf-8'))
                    spans.append(_Span(key, begin, end, quote, controls[0]))
                    units.append(Unit(key=key, source=value, speaker=speaker, order=number - 1))
                    if len(units) > MAX_UNITS:
                        _fail('limit', 'RPY source exceeds 100000 editable literals')
            offset += line_size
        state = _Snapshot(sha256(raw).hexdigest(), tuple(config['characters']), tuple(spans))
        return Document(self.format_id, raw, tuple(units), state, tuple(diagnostics))

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            _fail('snapshot', 'RPY requires its original plain source document')
        checked = self.parse(document.raw, config)
        if (document.format_id != self.format_id or document.api_version != 1
                or document.units != checked.units or type(document.state) is not _Snapshot
                or document.state != checked.state or document.diagnostics != checked.diagnostics
                or not isinstance(translations, Mapping)):
            _fail('snapshot', 'RPY document or source-only configuration changed')
        known = {unit.key: unit.source for unit in checked.units}
        if any(type(key) is not str or key not in known for key in translations):
            _fail('unknown_key', 'RPY translation must select an editable physical-line key')
        changed, projected = {}, len(document.raw)
        for span in checked.state.spans:
            self.cancellation.check()
            if span.key not in translations:
                continue
            requested = translations[span.key]
            if type(requested) is not str or len(requested) > MAX_LITERAL or not _valid_text(requested):
                _fail('text', 'RPY translation requires bounded text without binary controls')
            value = ''.join(span.controls) if requested == '' else requested
            controls = _controls(value)
            if controls is None or controls[0] != span.controls or (requested != '' and not controls[1]):
                _fail('control', 'RPY translations must retain every raw tag/interpolation/escape token in order')
            if value == known[span.key]:
                continue
            encoded = _encode(value, span.quote)
            if len(encoded) > MAX_LITERAL:
                _fail('limit', 'RPY translated literal exceeds 1 MiB after escaping')
            changed[span.key] = encoded
            projected += len(encoded) - (span.stop - span.start)
        if projected > MAX_BYTES:
            _fail('limit', 'RPY translated source exceeds 16 MiB')
        if not changed:
            return document.raw
        output, position = bytearray(), 0
        for span in checked.state.spans:
            self.cancellation.check()
            output.extend(document.raw[position:span.start])
            output.extend(changed.get(span.key, document.raw[span.start:span.stop]))
            position = span.stop
        output.extend(document.raw[position:])
        result = bytes(output)
        reparsed = self.parse(result, config)
        expected = [(unit.key, translations.get(unit.key, unit.source), unit.speaker) for unit in checked.units
                    if translations.get(unit.key, unit.source) != '']
        if [(unit.key, unit.source, unit.speaker) for unit in reparsed.units] != expected:
            _fail('structure', 'RPY edit changed the source literal structure')
        return result
