# SPDX-License-Identifier: MIT AND GPL-3.0-only
# Pre-existing component: MIT. Original 2026-10-29 guard contributions: GPL-3.0-only.
"""Independent KAG text spans. Commands and TJS are retained, never evaluated."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

from . import hashihime, kag_collage, kag_labels, kag_unicode, kag_wrap, marco, marco_ruby, morgana, nora, nora_single
from . import nora_labels, nora_matched, seven_days_ui_literals

_LOCAL = {impl.VARIANT: impl for impl in (
    hashihime, kag_collage, kag_labels, kag_unicode, kag_wrap, marco, marco_ruby, morgana, nora, nora_single,
    nora_labels, nora_matched, seven_days_ui_literals)}
_LOCAL[kag_unicode.LOCAL] = kag_unicode
_LOCAL[kag_unicode.LOCAL_PAIR] = kag_unicode
_LOCAL[kag_unicode.AUTO] = kag_unicode

MAX_BYTES = 64 * 1024**2
MAX_UNITS = 100000
MAX_TEXT = 1000000
MAX_CONTROLS = 250000
MAX_BLOCK_DEPTH = 128
ENCODINGS = {'utf-8', 'utf-8-sig', 'utf-16-le', 'utf-16-be', 'cp932'}
BLOCKS = {'iscript': 'endscript', 'ignore': 'endignore', 'macro': 'endmacro'}
_DISPLAY_COMMANDS = frozenset(('p', 'r', 'l', 'cm', 'ct', 'er', 'jump', 'call', 'link',
                               'font', 'image', 'locate', 'wait'))
_NAMED = 'kag-nm-literal-v1'
# A conservative subset of a game-specific macro. Only the literal t
# attribute supplies a name. The optional voice ID is never a speaker.
_NM = re.compile(
    r'\[nm[ \t]+t=(?:"([\w .・ー々ヶ〜\-]{1,96})"|([\w・ー々ヶ\-]{1,96}))'
    r'(?:[ \t]+s=(?:"[A-Za-z0-9_-]{1,100}"|[A-Za-z0-9_-]{1,100}))?[ \t]*\]'
)


@dataclass(frozen=True)
class Snapshot:
    digest: str
    settings: tuple
    encoding: str
    bom: bytes
    text: str
    spans: tuple


class KagScenario:
    api_version = 1
    format_id = 'vn_kirikiri:kag'
    version = '1.0.0'

    def validate_config(self, config):
        if (isinstance(config, Mapping) and type(config.get('variant')) is str
                and config.get('variant') in _LOCAL):
            return _LOCAL[config['variant']].validate_config(config)
        if (not isinstance(config, Mapping) or any(type(key) is not str for key in config)
                or set(config) != {'variant', 'encoding'}
                or type(config['variant']) is not str or config['variant'] not in ('kag-text-v1', _NAMED)
                or type(config['encoding']) is not str or config['encoding'] not in ENCODINGS):
            raise FormatError('config', 'Select a supported KAG variant and an explicit encoding')

    def _capture_config(self, config):
        if not isinstance(config, Mapping):
            raise FormatError('config', 'KAG configuration must be a mapping')
        captured = {}
        for key in config:
            if (type(key) is not str or len(key) > 8 or key not in {'variant', 'encoding', 'speakers', 'locale', 'dialect'}
                    or key in captured or len(captured) >= 4):
                raise FormatError('config', 'KAG configuration requires unique known keys')
            value = config[key]
            if key == 'speakers' and type(value) in (list, tuple) and len(value) <= 256:
                captured[key] = tuple(value)
                continue
            if type(value) is not str or len(value) > 32:
                raise FormatError('config', 'KAG configuration values must be bounded strings')
            captured[key] = value
        if len(captured) > 3 and (captured.get('variant') != morgana.VARIANT
                                  or captured.keys() != {'variant', 'encoding', 'speakers', 'dialect'}):
            raise FormatError('config', 'Only a pinned Morgana caption dialect may include speaker IDs')
        self.validate_config(captured)
        return captured

    @staticmethod
    def _capture_targets(translations, known):
        captured, changed_characters = {}, 0
        maximum_key = max((len(key) for key in known), default=0)
        for key in translations:
            if type(key) is not str or len(key) > maximum_key or key not in known:
                raise FormatError('unknown_key', 'Translation refers to an unknown text span')
            if key in captured or len(captured) >= len(known):
                raise FormatError('limit', 'KAG target mapping exceeds its unique known span budget')
            value = translations[key]
            if type(value) is not str or len(value) > MAX_TEXT:
                raise FormatError('text', 'KAG targets must be bounded exact strings')
            if value != known[key]:
                # This monotonic lower bound cannot exceed a valid final
                # output. Check it before scanning/escaping any target text.
                changed_characters += len(value)
                if changed_characters > MAX_BYTES:
                    raise FormatError('limit', 'Changed KAG targets exceed the aggregate character budget')
            captured[key] = value
        return captured

    @staticmethod
    def _decode(raw, encoding):
        bom = b''
        for prefix, actual in ((b'\xef\xbb\xbf', 'utf-8'), (b'\xff\xfe', 'utf-16-le'),
                               (b'\xfe\xff', 'utf-16-be')):
            if raw.startswith(prefix):
                if encoding not in ({'utf-8', 'utf-8-sig'} if actual == 'utf-8' else {actual}):
                    raise FormatError('encoding', 'BOM does not match the selected encoding')
                bom, raw = prefix, raw[len(prefix):]
                break
        actual = 'utf-8' if encoding == 'utf-8-sig' else encoding
        try:
            text = raw.decode(actual, errors='strict')
            if any(ord(char) < 32 and char not in '\t\r\n' for char in text):
                raise ValueError()
            return text, actual, bom
        except (UnicodeError, ValueError) as error:
            raise FormatError('encoding', 'Expected plain text in the pinned encoding; binary or transformed scripts are unsupported') from error

    @staticmethod
    def _tag(text, start):
        """A quote-aware lexical delimiter, not a TJS parser or evaluator."""
        position, quote = start + 1, None
        while position < len(text):
            char = text[position]
            if char in '\r\n':
                raise FormatError('syntax', 'Multiline or unterminated tags require a separate parser variant')
            if quote:
                if char == '\\':
                    position += 2
                    continue
                if char == quote:
                    quote = None
            elif char in '\"\'':
                quote = char
            elif char == ']':
                body = text[start + 1:position].strip()
                name = re.match(r'[a-zA-Z_][a-zA-Z0-9_]*', body)
                if name is None:
                    raise FormatError('syntax', 'Unknown tag syntax requires a separate parser variant')
                return position + 1, name[0].lower()
            position += 1
        raise FormatError('syntax', 'Unterminated KAG tag')

    def parse(self, raw, config):
        return self._parse_scenario(raw, config, require_display=False)

    def _parse_scenario(self, raw, config, *, require_display):
        # Capture the caller mapping before any of its subsequent lookups can
        # change the pinned encoding/variant during parsing.
        config = self._capture_config(config)
        if config['variant'] in _LOCAL:
            return _LOCAL[config['variant']].parse(raw, config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            raise FormatError('limit', 'Scenario exceeds 64 MiB')
        text, encoding, bom = self._decode(raw, config['encoding'])
        if any(char in text for char in '\v\f\x85\u2028\u2029'):
            raise FormatError('syntax', 'Unsupported line delimiter')
        units, spans, stack = [], [], []
        named = config['variant'] == _NAMED
        display = False
        offset, line, controls, control_count = 0, 1, 0, 0
        for physical in text.splitlines(keepends=True):
            # Only bind a directly adjacent span on the same physical line.
            # Stop at every control, including np, wvl, l and wveh.
            speaker = None
            content = physical.rstrip('\r\n')
            stripped = content.lstrip(' \t')
            if stack and stack[-1] == 'endscript':
                if stripped.strip() in {'[endscript]', '@endscript'}:
                    stack.pop()
                offset += len(physical)
                line += 1
                controls = 0
                continue
            if stripped.startswith('@'):
                control_count += 1
                if control_count > MAX_CONTROLS:
                    raise FormatError('limit', 'Scenario exceeds its control-token budget')
                command = re.match(r'@([a-zA-Z_][a-zA-Z0-9_]*)', stripped)
                if command is None:
                    raise FormatError('syntax', 'Invalid command line')
                name = command[1].lower()
                if require_display and not stack and name in _DISPLAY_COMMANDS:
                    display |= stripped[command.end():command.end() + 1] in ('', ' ', '\t')
                if stack and name == stack[-1]:
                    stack.pop()
                elif name in BLOCKS:
                    if len(stack) >= MAX_BLOCK_DEPTH:
                        raise FormatError('limit', 'Scenario exceeds its block-depth budget')
                    stack.append(BLOCKS[name])
                elif name in BLOCKS.values():
                    raise FormatError('syntax', 'Unexpected block terminator')
                offset += len(physical)
                line += 1
                controls = 0
                continue
            if stripped.startswith((';', '*')):
                offset += len(physical)
                line += 1
                controls = 0
                continue
            pos = 0
            while pos < len(content):
                if content[pos] == '[' and not content.startswith('[[', pos):
                    control_count += 1
                    if control_count > MAX_CONTROLS:
                        raise FormatError('limit', 'Scenario exceeds its control-token budget')
                    end, name = self._tag(content, pos)
                    if named:
                        speaker = None
                        if name == 'nm' and not stack and end - pos <= 256:
                            literal = _NM.fullmatch(content, pos, end)
                            if literal:
                                speaker = (literal[1] or literal[2]).strip() or None
                    if require_display and not stack and name in _DISPLAY_COMMANDS:
                        body = content[pos + 1:end - 1].lstrip()
                        display |= body[len(name):len(name) + 1] in ('', ' ', '\t')
                    if stack and name == stack[-1]:
                        stack.pop()
                    elif name in BLOCKS:
                        if len(stack) >= MAX_BLOCK_DEPTH:
                            raise FormatError('limit', 'Scenario exceeds its block-depth budget')
                        stack.append(BLOCKS[name])
                        if name == 'iscript':
                            if content[end:].strip():
                                raise FormatError('syntax', 'Inline code blocks need a dedicated parser variant')
                            pos = len(content)
                            continue
                    elif name in BLOCKS.values():
                        raise FormatError('syntax', 'Unexpected block terminator')
                    controls += 1
                    pos = end
                    continue
                start = pos
                while pos < len(content):
                    if content.startswith('[[', pos):
                        pos += 2
                    elif content[pos] == '[':
                        break
                    else:
                        pos += 1
                value = content[start:pos]
                left, right = len(value) - len(value.lstrip(' \t')), len(value.rstrip(' \t'))
                if not stack and right > left:
                    original = value[left:right].replace('[[', '[')
                    if len(original) > MAX_TEXT:
                        raise FormatError('limit', 'Scenario text span exceeds 1000000 characters')
                    key = f'line-{line}-span-{controls}'
                    units.append(Unit(key=key, source=original, order=len(units), speaker=speaker))
                    spans.append((key, offset + start + left, offset + start + right, not content[:start + left].strip(' \t')))
                    if len(units) > MAX_UNITS:
                        raise FormatError('limit', 'Scenario exceeds 100000 text spans')
            offset += len(physical)
            line += 1
            controls = 0
        if stack:
            raise FormatError('syntax', 'Unterminated code, macro or ignored block')
        if named and not any(unit.speaker for unit in units):
            raise FormatError('syntax', 'No supported literal nm speaker in visible dialogue')
        if require_display and not display:
            raise FormatError('syntax', 'Expected a KAG display command outside excluded spans')
        state = Snapshot(sha256(raw).hexdigest(), tuple(sorted(config.items())), encoding, bom, text, tuple(spans))
        return Document(self.format_id, raw, tuple(units), state)

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError('snapshot', 'KAG requires its inspected document')
        # Capture identity and immutable raw bytes before config callbacks run.
        raw = document.raw
        identity = (document.format_id, document.units, document.state,
                    document.diagnostics, document.api_version)
        config = self._capture_config(config)
        if config['variant'] in _LOCAL:
            if document.raw != raw or identity != (document.format_id, document.units, document.state,
                                                    document.diagnostics, document.api_version):
                raise FormatError('snapshot', 'Scenario changed while capturing its settings')
            return _LOCAL[config['variant']].render(document, translations, config)
        # Reparse original bytes instead of trusting a caller-supplied private snapshot.
        checked = self.parse(raw, config)
        if (document.raw != raw or document.format_id != self.format_id or document.units != checked.units
                or identity != (document.format_id, document.units, document.state,
                                document.diagnostics, document.api_version)
                or type(document.api_version) is not int or document.api_version != 1
                or document.state != checked.state or not isinstance(translations, Mapping)):
            raise FormatError('snapshot', 'Scenario snapshot or pinned variant changed')
        # Mapping iteration/lookups are caller callbacks. Capture their values
        # once and reject a callback that changed the inspected document.
        known = {unit.key: unit.source for unit in checked.units}
        translations = self._capture_targets(translations, known)
        if (document.raw != checked.raw or document.format_id != checked.format_id
                or identity != (document.format_id, document.units, document.state,
                                document.diagnostics, document.api_version)
                or document.units != checked.units or document.state != checked.state):
            raise FormatError('snapshot', 'Scenario snapshot changed while reading translations')
        patches = []
        for key, start, end, at_line_start in checked.state.spans:
            if key not in translations or translations[key] == known[key]:
                continue
            value = translations[key]
            if (type(value) is not str or len(value) > MAX_TEXT or
                    any(char in value for char in '\x00\r\n\v\f\x85\u2028\u2029')):
                raise FormatError('text', 'Text must fit a single KAG span; new control lines are not allowed')
            if at_line_start and value.lstrip(' \t').startswith(('@', '*', ';')):
                raise FormatError('text', 'A translation cannot create a KAG command, label or comment')
            if value != value.strip(' \t'):
                raise FormatError('text', 'Leading and trailing span spacing belongs to the unchanged scenario layout')
            patches.append((start, end, value.replace('[', '[[')))
        if not patches:
            return checked.raw
        projected = len(checked.state.text) + sum(len(value) - (end - start) for start, end, value in patches)
        if projected > MAX_BYTES:
            raise FormatError('limit', 'Rendered scenario exceeds its character budget')
        # CP932 permits different byte sequences for the same Unicode character.
        # Re-encoding the whole scenario would silently canonicalize command or
        # unselected text bytes. Locate each patch, verify its byte boundaries,
        # and copy every unchanged source span verbatim.
        source = checked.raw[len(checked.state.bom):]
        parts, previous, byte_position, projected_bytes, changed_bytes = [], 0, 0, len(checked.raw), 0
        try:
            for start, end, value in patches:
                gap = checked.state.text[previous:start]
                original = checked.state.text[start:end]
                gap_size = len(gap.encode(checked.state.encoding, errors='strict'))
                original_size = len(original.encode(checked.state.encoding, errors='strict'))
                gap_bytes = source[byte_position:byte_position + gap_size]
                original_bytes = source[byte_position + gap_size:byte_position + gap_size + original_size]
                if (gap_bytes.decode(checked.state.encoding, errors='strict') != gap
                        or original_bytes.decode(checked.state.encoding, errors='strict') != original):
                    raise FormatError('encoding', 'Source byte boundaries cannot be preserved in the selected encoding')
                encoded = value.encode(checked.state.encoding, errors='strict')
                projected_bytes += len(encoded) - original_size
                changed_bytes += len(encoded)
                if changed_bytes > MAX_BYTES:
                    raise FormatError('limit', 'Rendered scenario exceeds 64 MiB')
                parts.extend((gap_bytes, encoded))
                byte_position += gap_size + original_size
                previous = end
            tail = source[byte_position:]
            if tail.decode(checked.state.encoding, errors='strict') != checked.state.text[previous:]:
                raise FormatError('encoding', 'Source tail cannot be preserved in the selected encoding')
            parts.append(tail)
            if projected_bytes > MAX_BYTES:
                raise FormatError('limit', 'Rendered scenario exceeds 64 MiB')
            output = checked.state.bom + b''.join(parts)
        except UnicodeError as error:
            raise FormatError('encoding', 'Translation is not representable in the original encoding') from error
        if len(output) > MAX_BYTES:
            raise FormatError('limit', 'Rendered scenario exceeds 64 MiB')
        reparsed = self.parse(output, config)
        desired = [(unit.key, translations.get(unit.key, unit.source)) for unit in checked.units]
        if [(unit.key, unit.source) for unit in reparsed.units] != [(key, value) for key, value in desired if value]:
            raise FormatError('structure', 'Translation changed scenario control structure')
        return output
