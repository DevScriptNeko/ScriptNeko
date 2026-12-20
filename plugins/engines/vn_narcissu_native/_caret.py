# SPDX-License-Identifier: GPL-3.0-only
"""Independent plain Ponscripter caret spans. See NARCISSU_FORMAT_FACTS.md."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

VARIANT = 'plain-ponscripter-textgosub-label-spans-v1'
VOICE_VARIANT = 'plain-ponscripter-textgosub-label-voice-spans-v2'
MAX_BYTES = 16 * 1024**2
MAX_UNITS = 100000
_LABEL = re.compile(r'^\*([A-Za-z_][A-Za-z_0-9]*)[ \t]*(?:;.*)?$')
_NAME = re.compile(r'[A-Za-z_][A-Za-z_0-9]{0,127}\Z')
_SPEED = re.compile(r'!(?:sd|[swd][0-9]+)\|?')
_MENU = re.compile(r'\^[ \t]*,[ \t]*\*')

_VOICE = re.compile(
    r'[ \t]*dwave[ \t]+(?P<channel>[0-4])[ \t]*,[ \t]*"w2(?P<sep>[/\\])(?P=channel)'
    r'(?P=sep)(?P<speaker>[A-Za-z][A-Za-z0-9]{0,20})[-_][0-9]{1,8}[A-Za-z]?\.ogg"[ \t]*',
    re.ASCII | re.IGNORECASE,
)


def _voice_speaker(physical, ordinal, section_start):
    # The admitted cue is a single preceding command in the same section.
    # Blank lines and comments do not consume the cue; executable syntax does.
    for prior in range(ordinal - 1, max(section_start - 1, ordinal - 4), -1):
        line = physical[prior].rstrip('\r\n').lstrip(' \t')
        if not line or line.startswith(';'):
            continue
        match = _VOICE.fullmatch(line)
        return match['speaker'] if match else None
    return None


@dataclass(frozen=True)
class _Snapshot:
    digest: str
    text: str
    bom: bytes
    sections: tuple
    spans: tuple


def _control(line, position, number):
    char = line[position]
    if char in '^@\\_[]':
        return position + 1
    if char == '/' and position == len(line) - 1:
        return position + 1
    if char == '~':
        end = line.find('~', position + 1)
        if end < 0 or end - position > 512:
            raise FormatError('syntax', 'Unterminated or oversized formatting block', f'line-{number}')
        return end + 1
    if char == '#':
        if line[position + 1:position + 2] and line[position + 1:position + 2] in '#@\\_/!':
            speed = _SPEED.match(line, position + 1)
            return speed.end() if speed else position + 2
        color = re.match(r'#[0-9A-Fa-f]{6}', line[position:])
        if color:
            return position + len(color[0])
        # A non-colour hash is literal in the reviewed engine. Retain it as an
        # opaque separator; reparsing prevents an edit from creating a colour.
        return position + 1
    if char == '!':
        speed = _SPEED.match(line, position)
        if speed:
            return speed.end()
        if line[position + 1:position + 2] in ('s', 'w', 'd'):
            raise FormatError('syntax', 'Unqualified speed control', f'line-{number}')
    if char == '{' and line[position + 1:position + 2] in ('%', '$', '?'):
        end = line.find('}', position + 2)
        if end < 0 or end - position > 512:
            raise FormatError('syntax', 'Unqualified interpolation', f'line-{number}')
        return end + 1
    return None


class PlainPonscripterLiterals:
    api_version = 1
    format_id = 'vn_ponscripter:plain-caret-literals'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping):
            raise FormatError('config', 'Expected an explicit Ponscripter configuration')
        keys = {'variant', 'encoding', 'sections'}
        binding = config.get('voice_binding_sha256')
        if config.get('variant') == VOICE_VARIANT and 'voice_binding_sha256' in config:
            if type(binding) is not str or not re.fullmatch(r'[a-f0-9]{64}', binding):
                raise FormatError('config', 'Voice wrapper requires an exact SHA-256 pin')
            keys.add('voice_binding_sha256')
        if (set(config) != keys
                or config['variant'] not in (VARIANT, VOICE_VARIANT) or config['encoding'] != 'utf-8'
                or type(config['sections']) is not list or not 1 <= len(config['sections']) <= 16):
            raise FormatError('config', 'Select the plain UTF-8 Ponscripter variant and explicit label intervals')
        for section in config['sections']:
            if (type(section) is not dict or set(section) != {'start_label', 'end_label'}
                    or type(section['start_label']) is not str or not _NAME.fullmatch(section['start_label'])
                    or (section['end_label'] is not None and
                        (type(section['end_label']) is not str or not _NAME.fullmatch(section['end_label'])))):
                raise FormatError('config', 'Label intervals require literal start and end labels; null ends at EOF')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            raise FormatError('limit', 'Plain Ponscripter input exceeds 16 MiB')
        bom = b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
        try:
            text = raw[len(bom):].decode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Plain Ponscripter requires strict UTF-8') from error
        if any((ord(char) < 32 and char not in '\t\r\n') or char in '\x7f\x85\u2028\u2029' for char in text):
            raise FormatError('encoding', 'Binary controls and unsupported line separators are not admitted')
        if (len(re.findall(r'(?mi)^[ \t]*textgosub\b', text)) != 1
                or len(re.findall(r'(?m)^[ \t]*textgosub[ \t]+\*[A-Za-z_0-9]+[ \t]*\r?$', text)) != 1):
            raise FormatError('variant', 'This variant requires one literal textgosub binding')
        if (len(re.findall(r'(?mi)^[ \t]*clickstr\b', text)) != 1
                or len(re.findall(r'(?m)^[ \t]*clickstr[ \t]+""[ \t]*,[ \t]*2[ \t]*\r?$', text)) != 1
                or re.search(r'(?mi)^[ \t]*defsub[ \t]+(?:textgosub|clickstr)\b', text)):
            raise FormatError('variant', 'This variant requires the reviewed empty click-string binding')
        physical = text.splitlines(keepends=True)
        labels = {}
        for number, line in enumerate(physical):
            match = _LABEL.fullmatch(line.rstrip('\r\n').strip(' \t'))
            if match:
                if match[1] in labels:
                    raise FormatError('variant', 'Duplicate label cannot define an unambiguous interval')
                labels[match[1]] = number
        sections = []
        for section in config['sections']:
            start, end = section['start_label'], section['end_label']
            if start not in labels or (end is not None and end not in labels):
                raise FormatError('variant', 'Configured literal section label is absent')
            bounds = (labels[start], labels[end] if end is not None else len(physical))
            if bounds[0] >= bounds[1]:
                raise FormatError('config', 'Literal section must have increasing label bounds')
            sections.append(bounds)
        sections.sort()
        if any(a[1] > b[0] for a, b in zip(sections, sections[1:])):
            raise FormatError('config', 'Literal section intervals cannot overlap')
        voice_cues = config['variant'] == VOICE_VARIANT
        if voice_cues:
            declared = re.findall(r'(?mi)^[ \t]*defsub[ \t]+dwave\b', text)
            binding = config.get('voice_binding_sha256')
            if declared or binding:
                wrapper_start = labels.get('dwave')
                if len(declared) != 1 or wrapper_start is None or binding is None:
                    raise FormatError('variant', 'Voice cues require an explicit native voice wrapper pin')
                wrapper_end = min((n for n in labels.values() if n > wrapper_start), default=len(physical))
                wrapper = ''.join(physical[wrapper_start:wrapper_end]).encode('utf8')
                if sha256(wrapper).hexdigest() != binding:
                    raise FormatError('variant', 'Voice wrapper differs from its qualified source')
        units, spans, offset = [], [], 0
        for ordinal, line in enumerate(physical):
            content = line.rstrip('\r\n')
            leading = len(content) - len(content.lstrip(' \t'))
            # Command arguments and multiline selection labels stay opaque.
            section_start = next((start for start, end in sections if start <= ordinal < end), None)
            if section_start is None or not content.startswith('^', leading) or _MENU.search(content):
                offset += len(line)
                continue
            speaker = _voice_speaker(physical, ordinal, section_start) if voice_cues else None
            position = start = leading + 1
            anchor = 0

            def emit(end):
                value = content[start:end]
                left = len(value) - len(value.lstrip(' \t'))
                right = max(left, len(value.rstrip(' \t')))
                if left != right:
                    key = f'line-{ordinal + 1}-control-{anchor}'
                    units.append(Unit(key, value[left:right], speaker=speaker, order=len(units)))
                    spans.append((key, offset + start + left, offset + start + right))
                    if len(units) > MAX_UNITS:
                        raise FormatError('limit', 'Plain Ponscripter exceeds 100000 literal spans')

            while position < len(content):
                end = _control(content, position, ordinal + 1)
                if end is None:
                    position += 1
                else:
                    emit(position)
                    anchor += 1
                    position = start = end
            emit(len(content))
            offset += len(line)
        return Document(self.format_id, raw, tuple(units),
                        _Snapshot(sha256(raw).hexdigest(), text, bom, tuple(sections), tuple(spans)))

    def render(self, document, translations, config):
        checked = self.parse(document.raw, config)
        if (document.format_id != self.format_id or document.units != checked.units
                or document.state != checked.state or not isinstance(translations, Mapping)):
            raise FormatError('snapshot', 'Plain Ponscripter snapshot differs from its source and configuration')
        known = {unit.key: unit.source for unit in checked.units}
        if set(translations) - set(known):
            raise FormatError('unknown_key', 'Translation references an unknown literal span')
        patches = []
        for key, start, end in checked.state.spans:
            value = translations.get(key, known[key])
            if type(value) is not str or len(value) > 1000000:
                raise FormatError('text', 'Translation must be a bounded Unicode string')
            if value == known[key]:
                continue
            if (value != value.strip(' \t') or any(ord(char) < 32 or ord(char) == 127 for char in value)
                    or any(char in value for char in '^@\\_~#{}%$[]\x85\u2028\u2029')
                    or re.search(r'![swd]', value) or value.endswith('/')):
                raise FormatError('text', 'Translation cannot introduce control syntax, newlines or boundary spacing')
            patches.append((start, end, value))
        if not patches:
            return document.raw
        if len(checked.state.text) + sum(len(value) - (end - start) for start, end, value in patches) > MAX_BYTES:
            raise FormatError('limit', 'Rendered plain Ponscripter exceeds its character budget')
        parts, previous = [], 0
        for start, end, value in patches:
            parts.extend((checked.state.text[previous:start], value))
            previous = end
        parts.append(checked.state.text[previous:])
        try:
            output = checked.state.bom + ''.join(parts).encode('utf-8', errors='strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Translation is not valid Unicode') from error
        if len(output) > MAX_BYTES:
            raise FormatError('limit', 'Rendered plain Ponscripter exceeds 16 MiB')
        again = self.parse(output, config)
        desired = [(unit.key, translations.get(unit.key, unit.source), unit.speaker) for unit in checked.units]
        if [(unit.key, unit.source, unit.speaker) for unit in again.units] != [row for row in desired if row[1]]:
            raise FormatError('structure', 'Translation changed the literal/control structure')
        return output
