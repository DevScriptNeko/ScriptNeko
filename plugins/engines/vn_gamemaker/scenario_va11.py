"""Own VA-11 Hall-A external UTF-8 text dialect, not GameMaker bytecode.

Field facts: Sukeban's 2018-10-22 developer article documents bracket commands,
speaker decoration and '#' wrapping. Commands are preserved, never evaluated.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Cancellation, Diagnostic, Document, FormatError, Unit

VARIANT = 'va11-bracket-utf8-v1'
MAX_BYTES = 16 * 1024**2
MAX_LINE = 128 * 1024
MAX_UNITS = 100000
MAX_TOKENS = 250000
MAX_TAG = 4096
_LINES = re.compile(r'[^\r\n]*(?:\r\n|\r|\n|$)')
_TOKENS = re.compile(r'\[[^\[\]\r\n]*\]|#|[\[\]]')
_TAG = re.compile(r'\[[A-Z_][A-Z_0-9]{0,31}:[^\[\]\r\n]*\]')
_SPEAKER = re.compile(r'^[ \t]*(?:\[[^\[\]\r\n]*\])*\[C:[0-9]+\]'
                      r'(?P<label>[^\[\]#:\r\n]{1,64}):\[C:C\]')


def fail(code, message):
    raise FormatError(code, message)


def literal(value):
    return (not any(char in '[]#\r\n\x85\u2028\u2029' or unicodedata.category(char).startswith('C')
                    for char in value))


@dataclass(frozen=True)
class _State:
    variant: str
    digest: bytes
    bom: bytes
    text: str
    spans: tuple


class Va11Script:
    api_version = 1
    format_id = 'vn_gamemaker:va11-txt'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation or Cancellation()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'VA11 requires its explicit external UTF-8 bracket-text variant')

    def parse(self, raw, config):
        self.validate_config(config)
        self.cancellation.check()
        if type(raw) is not bytes or len(raw) > MAX_BYTES:
            fail('limit', 'VA11 text exceeds its 16 MiB source budget')
        bom = b'\xef\xbb\xbf' if raw.startswith(b'\xef\xbb\xbf') else b''
        try:
            text = raw[len(bom):].decode('utf-8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'VA11 requires strict UTF-8 without guessing another encoding') from error
        units, spans, diagnostics, tokens = [], [], [], 0
        for number, match in enumerate(_LINES.finditer(text)):
            if match.start() == match.end():
                continue
            self.cancellation.check()
            physical = match[0]
            body = physical.rstrip('\r\n')
            if len(body.encode('utf-8')) > MAX_LINE:
                fail('limit', 'VA11 physical line exceeds its 128 KiB budget')
            speaker_match = _SPEAKER.match(body)
            speaker = speaker_match['label'].strip(' \t') if speaker_match else None
            label_span = ((speaker_match.start('label'), speaker_match.end('label') + 1)
                          if speaker_match else None)
            candidates, cursor, ordinal, bad = [], 0, 0, False
            for token in _TOKENS.finditer(body):
                tokens += 1
                if tokens > MAX_TOKENS:
                    fail('limit', 'VA11 source exceeds its command/anchor budget')
                if not tokens % 256:
                    self.cancellation.check()
                candidates.append((cursor, token.start(), ordinal))
                ordinal += 1
                value = token[0]
                if value != '#' and (len(value) > MAX_TAG or not _TAG.fullmatch(value)):
                    bad = True
                cursor = token.end()
            candidates.append((cursor, len(body), ordinal))
            if bad:
                diagnostics.append(Diagnostic('opaque_line', 'Malformed or unsupported bracket syntax retained unchanged',
                                              f'line-{number:06d}', 'warning'))
                continue
            for start, end, anchor in candidates:
                if label_span and start <= label_span[0] and end >= label_span[1]:
                    continue  # Exact original speaker label, including its colon, stays native.
                native = body[start:end]
                value = native.strip(' \t')
                if not value:
                    continue
                key = f'line-{number:06d}-text-{anchor:04d}'
                if not literal(value):
                    diagnostics.append(Diagnostic('opaque_literal', 'Unsupported literal control bytes retained unchanged', key, 'info'))
                    continue
                begin = match.start() + start + len(native) - len(native.lstrip(' \t'))
                finish = match.start() + end - len(native) + len(native.rstrip(' \t'))
                units.append(Unit(key=key, source=value, speaker=speaker, order=len(units)))
                spans.append((key, begin, finish))
                if len(units) > MAX_UNITS:
                    fail('limit', 'VA11 source exceeds its 100000 literal budget')
        self.cancellation.check()
        state = _State(VARIANT, sha256(raw).digest(), bom, text, tuple(spans))
        return Document(self.format_id, raw, tuple(units), state, tuple(diagnostics))

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'VA11 requires its parsed document')
        checked = self.parse(document.raw, config)
        if (document.format_id != self.format_id or document.api_version != 1
                or type(document.state) is not _State or document.state != checked.state
                or document.units != checked.units or document.diagnostics != checked.diagnostics):
            fail('snapshot', 'VA11 document differs from its canonical source snapshot')
        known = {unit.key: unit.source for unit in checked.units}
        if not isinstance(translations, Mapping):
            fail('contract', 'VA11 translations must be a literal mapping')
        if any(type(key) is not str or key not in known for key in translations):
            fail('unknown_key', 'VA11 translation refers to an absent or opaque literal')
        patches, projected = [], len(document.raw)
        for key, start, end in checked.state.spans:
            self.cancellation.check()
            target = translations.get(key, known[key])
            if (type(target) is not str or len(target) > MAX_LINE or target != target.strip(' \t')
                    or not literal(target)):
                fail('control', 'VA11 target cannot introduce commands, wrapping anchors, physical newlines or boundary spacing')
            encoded = target.encode('utf-8', 'strict')
            if len(encoded) > MAX_LINE:
                fail('limit', 'VA11 target exceeds its 128 KiB UTF-8 byte budget')
            if target == known[key]:
                continue
            projected += len(encoded) - len(known[key].encode('utf-8'))
            if projected > MAX_BYTES:
                fail('limit', 'VA11 translated source exceeds its byte budget')
            patches.append((start, end, target))
        if not patches:
            return document.raw
        parts, previous = [], 0
        for start, end, target in patches:
            parts.extend((checked.state.text[previous:start], target))
            previous = end
        parts.append(checked.state.text[previous:])
        result = checked.state.bom + ''.join(parts).encode('utf-8', 'strict')
        reparsed = self.parse(result, config)
        expected = [(unit.key, translations.get(unit.key, unit.source), unit.speaker) for unit in checked.units
                    if translations.get(unit.key, unit.source)]
        if [(unit.key, unit.source, unit.speaker) for unit in reparsed.units] != expected:
            fail('structure', 'VA11 edit changed literal anchors, speaker context or control structure')
        return result
