"""Independent explicit WH English text lexer; no command evaluation.

SPDX-License-Identifier: GPL-3.0-only
Original MIT notice remains in LICENSE; guard/literal-hash contributions use
GPL-3.0-only, with full terms in GPL-3.0.md.

Primary source and license gate: docs/development/game-plugin-rewrite/
PONSCRIPTER_FORMAT_FACTS.md. No engine or game implementation is included.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

VARIANT = 'umineko-wh-en-v1'
CONFIG = {'variant': VARIANT, 'encoding': 'utf-8', 'source_language': 'en'}
LITERAL_HASH_VARIANT = 'umineko-wh-en-literal-hash-v1'
LITERAL_HASH_CONFIG = dict(CONFIG, variant=LITERAL_HASH_VARIANT)
MAX_BYTES = 64 * 1024**2
MAX_UNITS = 100000
_SPEED = re.compile(r'!(?:sd|[swd][0-9]+)')
_COLOR = re.compile(r'#[0-9a-fA-F]{6}')
_VARIABLE = re.compile(r'[%$](?:%?(?:[A-Za-z_][A-Za-z_0-9]*|[0-9]+))')
_OVERRIDE = re.compile(r'(?mi)^[ \t]*(?:defsub[ \t]+(?:langen|textgosub)\b|\*[ \t]*langen\b)')
_TEXTGOSUB = re.compile(r'(?m)^[ \t]*textgosub[ \t]+\*[A-Za-z_0-9]+[ \t]*\r?$')


@dataclass(frozen=True)
class _Snapshot:
    digest: str
    text: str
    bom: bytes
    spans: tuple
    variant: str


def _bad(message, line):
    raise FormatError('syntax', message, f'line-{line}')


def _control(text, position, inside, line, *, literal_hash=False):
    """Return one retained control's ending, or None for ordinary prose."""
    char = text[position]
    if char in '^@\\_':
        return position + 1
    if char == '/' and position == len(text) - 1:
        return position + 1
    if char == '!':
        match = _SPEED.match(text, position)
        if match:
            return match.end()
        if text[position + 1:position + 2] in {'s', 'w', 'd'}:
            _bad('Unsupported or malformed WH text-speed control', line)
    if char == '#':
        match = _COLOR.match(text, position)
        if match:
            return match.end()
        if text[position + 1:position + 2] in set('#@\\_/!'):
            return position + 2
        if literal_hash:
            return None
        _bad('Unsupported WH hash escape or colour syntax', line)
    if char == '~':
        end = text.find('~', position + 1)
        if end < 0 or end - position > 512:
            _bad('Unterminated or oversized WH formatting block', line)
        # Formatting bodies are opaque; not evaluated or offered as text.
        return end + 1
    if char == '{' and text[position + 1:position + 2] in {'%', '$', '?'}:
        end = text.find('}', position + 2)
        if (end < 0 or end - position > 512 or
                re.fullmatch(r'[?$%A-Za-z_0-9+*/()\[\] \t-]+', text[position + 1:end]) is None):
            _bad('Unsupported WH variable interpolation syntax', line)
        return end + 1
    if char in '%$':
        match = _VARIABLE.match(text, position)
        if match:
            return match.end()
    return None


def _configuration(config):
    """Read a caller mapping once; all later work uses private builtin strings."""
    if not isinstance(config, Mapping):
        raise FormatError('config', 'WH configuration requires an explicit mapping')
    copied = {}
    for number, key in enumerate(config):
        if (number >= 3 or type(key) is not str or len(key) > 32
                or key not in {'variant', 'encoding', 'source_language'} or key in copied):
            raise FormatError('config', 'WH configuration requires exactly three known string keys')
        value = config[key]
        if type(value) is not str or len(value) > 64:
            raise FormatError('config', 'WH configuration requires bounded exact string values')
        copied[key] = value
    if (set(copied) != {'variant', 'encoding', 'source_language'}
            or copied['variant'] not in (VARIANT, LITERAL_HASH_VARIANT)
            or copied['encoding'] != 'utf-8' or copied['source_language'] != 'en'):
        raise FormatError('config', 'Select the explicit Umineko WH variant, UTF-8 and English source')
    return copied


def _identity(document):
    """Capture only typed immutable facts, before any caller mapping callbacks."""
    if (type(document) is not Document or type(document.raw) is not bytes
            or len(document.raw) > MAX_BYTES or type(document.format_id) is not str
            or type(document.api_version) is not int or document.api_version != 1
            or type(document.units) is not tuple or len(document.units) > MAX_UNITS
            or type(document.diagnostics) is not tuple or document.diagnostics):
        raise FormatError('snapshot', 'WH requires its original exact document snapshot')
    units = []
    for unit in document.units:
        if (type(unit) is not Unit or type(unit.key) is not str or len(unit.key) > 128
                or type(unit.source) is not str or len(unit.source) > MAX_BYTES
                or (unit.target is not None and type(unit.target) is not str)
                or (unit.speaker is not None and type(unit.speaker) is not str)
                or type(unit.gender) is not str or type(unit.order) is not int):
            raise FormatError('snapshot', 'WH unit identity requires builtin immutable fields')
        units.append((unit.key, unit.source, unit.target, unit.speaker, unit.gender, unit.order))
    state = document.state
    if (type(state) is not _Snapshot or type(state.digest) is not str or len(state.digest) != 64
            or type(state.text) is not str or len(state.text) > MAX_BYTES
            or type(state.bom) is not bytes or state.bom not in (b'', b'\xef\xbb\xbf')
            or type(state.variant) is not str or len(state.variant) > 64
            or type(state.spans) is not tuple or len(state.spans) > MAX_UNITS):
        raise FormatError('snapshot', 'WH private identity requires its original bounded fields')
    for span in state.spans:
        if (type(span) is not tuple or len(span) != 3 or type(span[0]) is not str
                or len(span[0]) > 128 or type(span[1]) is not int or type(span[2]) is not int
                or not 0 <= span[1] <= span[2] <= len(state.text)):
            raise FormatError('snapshot', 'WH span identity requires typed native bounds')
    return (document.raw, document.format_id, document.api_version, tuple(units),
            (state.digest, state.text, state.bom, tuple(state.spans), state.variant))


def _unchanged(document, identity):
    if _identity(document) != identity:
        raise FormatError('snapshot', 'Caller mutated the WH document during mapping callbacks')


def _targets(translations, known):
    """Bound all proposed work before inspecting any changed text contents."""
    if not isinstance(translations, Mapping):
        raise FormatError('snapshot', 'WH translations require a bounded mapping')
    copied, changed_characters = {}, 0
    for number, key in enumerate(translations):
        if number >= MAX_UNITS:
            raise FormatError('limit', 'WH target mapping exceeds 100000 entries')
        if type(key) is not str or len(key) > 128 or key not in known or key in copied:
            raise FormatError('unknown_key', 'Translation requires one exact known WH text key')
        value = translations[key]
        if type(value) is not str or len(value) > 1000000:
            raise FormatError('text', 'WH translation must be a bounded exact string')
        if value != known[key]:
            changed_characters += len(value)
            if changed_characters > MAX_BYTES:
                raise FormatError('limit', 'Aggregate changed WH targets exceed the text-work budget')
        copied[key] = value
    return copied


_WORD = re.compile(r'[A-Za-z_][A-Za-z_0-9]*')
_LABEL = re.compile(r'[A-Za-z_0-9]+')
_NEWLINE = re.compile(r'\r\n|\r|\n')


def _physical_lines(text):
    start = 0
    for ending in _NEWLINE.finditer(text):
        yield text[start:ending.end()]
        start = ending.end()
    if start < len(text):
        yield text[start:]


def _caret_argument_end(content, start):
    """Skip a native caret string argument, including opaque formatting tags."""
    position = start + 1
    while position < len(content):
        char = content[position]
        if char == '^':
            return position + 1
        if char == '~':
            if content[position:position + 2] == '~~':
                position += 2
                continue
            end = content.find('~', position + 1)
            if end < 0:
                raise FormatError('variant', 'Unclosed formatting in a caret argument requires review')
            position = end + 1
            continue
        position += 1
    return position


def _marked_text_end(content, start):
    """Caret continuations stay text until a raw native click/page marker."""
    position = start + 1
    while position < len(content):
        char = content[position]
        if char in '@\\':
            return position + 1
        if char == '~':
            if content[position:position + 2] == '~~':
                position += 2
                continue
            end = content.find('~', position + 1)
            if end < 0:
                raise FormatError('variant', 'Unclosed formatting in marked text requires review')
            position = end + 1
            continue
        position += 1
    return position


def _binding_guard(text):
    # Retain the old LF/CRLF exact declaration admission. In particular, bare
    # CR headers cannot become a fallback by virtue of the new command scan.
    exact = 0
    for _ in _TEXTGOSUB.finditer(text):
        exact += 1
        if exact > 1:
            raise FormatError('variant', 'This WH variant requires one explicit textgosub label binding')
    if exact != 1:
        raise FormatError('variant', 'This WH variant requires one explicit textgosub label binding')
    if _OVERRIDE.search(text):
        raise FormatError('variant', 'A script override of the English language command needs separate review')
    observed = 0
    for physical in _physical_lines(text):
        content = physical.rstrip('\r\n')
        beginning = len(content) - len(content.lstrip(' \t'))
        if beginning == len(content):
            continue
        first = content[beginning]
        # Unmarked text can stop at raw click markers or custom click strings.
        # A bare reserved word in that unmodelled scope is refused, not assumed
        # harmless. Quotes there are text bytes, not parseStr argument quotes.
        unmarked = first in '"@\\/%?$[(!#,' or first.isdigit() or ord(first) >= 128
        arguments = False
        ignore_click = False
        conditional = False
        conditional_reserved = None
        position = beginning
        while position < len(content):
            char = content[position]
            if char in ' \t' or unmarked and ord(char) >= 128:
                # Native SKIP_SPACE and multibyte text do not clear the
                # unmarked token's underscore click-ignore flag.
                position += 1
                continue
            if char == ';' and not unmarked:
                break
            if char == '"':
                if not unmarked and arguments:
                    # Primary parseStr has no backslash quote escape.
                    end = content.find('"', position + 1)
                    position = len(content) if end < 0 else end + 1
                else:
                    unmarked = True
                    ignore_click = False
                    position += 1
                continue
            if char == '^':
                if conditional:
                    if conditional_reserved is None:
                        conditional_reserved = re.search(r'(?i)\btextgosub\b', content[position:]) is not None
                    if conditional_reserved:
                        raise FormatError('variant', 'Reserved command in an ambiguous conditional caret scope requires review')
                if unmarked or not arguments:
                    position = _marked_text_end(content, position)
                    # readToken has consumed the click marker, leaving any
                    # following colon/command for the next native token.
                    unmarked, arguments = False, False
                    ignore_click = False
                else:
                    position = _caret_argument_end(content, position)
                continue
            if char in '@\\':
                if unmarked and ignore_click:
                    # Native unmarked text ignores the next ordinary click
                    # after an underscore; a semicolon there is still prose.
                    ignore_click = False
                else:
                    unmarked, arguments = False, False
                position += 1
                continue
            if char == ':':
                if not unmarked:
                    arguments = False
                    conditional = False
                ignore_click = False
                position += 1
                continue
            if char == '*' and not unmarked:
                start = position + 1
                while start < len(content) and content[start] in ' \t':
                    start += 1
                match = _LABEL.match(content, start)
                if match:
                    if match.end() - start == 6 and content[start:match.end()].lower() == 'langen':
                        raise FormatError('variant', 'A script override of the English language command needs separate review')
                    position = match.end()
                    continue
            if char in '%$?':
                start = position + 1
                if start < len(content) and content[start] == '%':
                    start += 1
                match = _LABEL.match(content, start)
                if match:
                    position = match.end()
                    continue
            match = _WORD.match(content, position)
            if match:
                stop = match.end()
                word = content[position:stop].lower() if stop - position in (2, 5, 6, 9) else ''
                if word == 'textgosub':
                    observed += 1
                    if (observed > 1 or position != beginning
                            or _TEXTGOSUB.fullmatch(content) is None):
                        raise FormatError('variant', 'Additional or unqualified textgosub command requires review')
                elif word in ('langen', 'langjp') and not unmarked:
                    after = stop
                    while after < len(content) and content[after] in ' \t':
                        after += 1
                    if after < len(content) and content[after] == '^':
                        position = after
                        arguments = False
                        conditional = False
                        continue
                elif word in ('if', 'notif') and not unmarked:
                    conditional = True
                elif word == 'defsub' and not unmarked:
                    following = re.match(r'[ \t]+(langen|textgosub)\b', content[stop:], re.IGNORECASE)
                    if following:
                        raise FormatError('variant', 'A script override of the English language command needs separate review')
                position = stop
                if not unmarked:
                    arguments = True
                else:
                    ignore_click = content[stop - 1] == '_'
                continue
            if unmarked:
                ignore_click = False
            position += 1
    if observed != 1:
        raise FormatError('variant', 'This WH variant requires one exact command binding outside opaque text')


class UminekoWHScenario:
    api_version = 1
    format_id = 'vn_ponscripter:umineko-wh-en'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        _configuration(config)

    def parse(self, raw, config):
        configuration = _configuration(config)
        return self._parse(raw, configuration)

    @staticmethod
    def _native_text_start(content, beginning):
        return beginning + 7 if content.startswith('langen^', beginning) else None

    def _parse(self, raw, config):
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            raise FormatError('limit', 'WH scenario exceeds 64 MiB')
        bom = b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
        try:
            text = raw[len(bom):].decode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'WH scenario requires untransformed strict UTF-8') from error
        if '\0' in text or any(char in text for char in '\v\f\x85\u2028\u2029'):
            raise FormatError('encoding', 'WH scenario has unsupported binary or line delimiters')
        _binding_guard(text)
        units, spans, offset = [], [], 0
        # Split only documented physical newlines; opaque command bytes survive.
        for number, physical in enumerate(text.splitlines(keepends=True), 1):
            content = physical.rstrip('\r\n')
            beginning = len(content) - len(content.lstrip(' \t'))
            start = self._native_text_start(content, beginning)
            if start is None:
                offset += len(physical)
                continue
            if any(ord(char) < 32 and char != '\t' for char in content):
                _bad('Control characters inside an English text line require a separate variant', number)
            position, anchor = start, 0

            def slot(end):
                value = content[start:end]
                left = len(value) - len(value.lstrip(' \t'))
                right = max(left, len(value.rstrip(' \t')))
                if right == left:
                    return
                key = f'line-{number}-control-{anchor}'
                units.append(Unit(key=key, source=value[left:right], order=len(units)))
                spans.append((key, offset + start + left, offset + start + right))
                if len(units) > MAX_UNITS:
                    raise FormatError('limit', 'WH scenario exceeds 100000 text slots')

            while position < len(content):
                # In the reviewed textgosub-enabled variant, caret markers
                # delimit successive text tokens rather than alternating into
                # arbitrary command argument parsing (ScriptHandler::readToken).
                end = _control(content, position, True, number,
                               literal_hash=config['variant'] == LITERAL_HASH_VARIANT)
                if end is None:
                    position += 1
                    continue
                slot(position)
                anchor += 1
                position = start = end
            slot(len(content))
            offset += len(physical)
        state = _Snapshot(sha256(raw).hexdigest(), text, bom, tuple(spans), config['variant'])
        return Document(self.format_id, raw, tuple(units), state)

    def render(self, document, translations, config):
        identity = _identity(document)
        raw = identity[0]
        configuration = _configuration(config)
        _unchanged(document, identity)
        if identity[-1][-1] != configuration['variant']:
            raise FormatError('snapshot', 'WH document belongs to a different pinned variant')
        checked = self._parse(raw, configuration)
        _unchanged(document, identity)
        if _identity(checked) != identity:
            raise FormatError('snapshot', 'WH source snapshot or pinned variant changed')
        known = {unit.key: unit.source for unit in checked.units}
        targets = _targets(translations, known)
        _unchanged(document, identity)
        literal_hash = configuration['variant'] == LITERAL_HASH_VARIANT
        if len(checked.state.text) + sum(len(value) - len(known[key])
                for key, value in targets.items() if value != known[key]) > MAX_BYTES:
            raise FormatError('limit', 'Rendered WH scenario exceeds its budget')
        patches = []
        for key, start, end in checked.state.spans:
            value = targets.get(key, known[key])
            if value == known[key]:
                continue
            if (value != value.strip(' \t') or
                    any(ord(char) < 32 or ord(char) == 127 for char in value) or
                    any(char in value for char in '^@\\_~{}%$\x85\u2028\u2029') or
                    ('#' in value and (not literal_hash or any(
                        _control(value, pos, True, 0, literal_hash=True) is not None
                        for pos, char in enumerate(value) if char == '#'))) or
                    _SPEED.search(value) or re.search(r'![swd]', value) or value.endswith('/')):
                raise FormatError('text', 'WH text cannot introduce controls, physical newlines or boundary spacing')
            patches.append((start, end, value))
        if not patches:
            _unchanged(document, identity)
            return checked.raw
        parts, previous = [], 0
        for start, end, value in patches:
            parts.extend((checked.state.text[previous:start], value))
            previous = end
        parts.append(checked.state.text[previous:])
        try:
            output = checked.state.bom + ''.join(parts).encode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'WH translation is not valid Unicode') from error
        if len(output) > MAX_BYTES:
            raise FormatError('limit', 'Rendered WH scenario exceeds 64 MiB')
        again = self._parse(output, configuration)
        desired = [(unit.key, targets.get(unit.key, unit.source)) for unit in checked.units]
        if [(unit.key, unit.source) for unit in again.units] != [(key, value) for key, value in desired if value]:
            raise FormatError('structure', 'Translation changed WH control structure or text slot keys')
        _unchanged(document, identity)
        return output
