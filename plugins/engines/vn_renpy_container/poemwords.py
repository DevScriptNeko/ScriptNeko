"""Versioned DDLC word-list literals; preserve all native scores and syntax.

Independent implementation; no game content is included. SPDX-License-Identifier:
GPL-3.0-only. Format observations and licensing context are documented in
DDLC_POEMWORDS_FACTS.md. Game files are never executed by this adapter.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

VARIANT = 'ddlc-poemwords-utf8-v1'
MAX_BYTES = 1024 * 1024
MAX_ROWS = 4096
MAX_WORD = 100


def fail(code, message, location=''):
    raise FormatError(code, message, location)


def freeze(value, *, limit):
    if not isinstance(value, Mapping):
        fail('mapping', 'Expected an immutable-compatible bounded mapping')
    output = {}
    try:
        for pair in value.items():
            if (type(pair) is not tuple or len(pair) != 2 or type(pair[0]) is not str
                    or pair[0] in output or len(output) >= limit):
                fail('mapping', 'Mapping keys must be unique bounded text')
            output[pair[0]] = pair[1]
    except FormatError:
        raise
    except Exception as error:
        raise FormatError('mapping', 'Mapping could not be captured') from error
    return output


def valid_word(value):
    if type(value) is not str or not 1 <= len(value) <= MAX_WORD or value != value.strip():
        return False
    # A word becomes a screen label, not an RPY expression. Exclude separators,
    # comment markers and Ren'Py formatting/interpolation delimiters. Unicode
    # letters and marks are UTF-8; exact game font coverage is not guaranteed.
    for char in value:
        category = unicodedata.category(char)
        if not (category[0] in ('L', 'M', 'N') or char in (' ', '-', "'", '\u2019')):
            return False
    return True


@dataclass(frozen=True)
class Span:
    key: str
    start: int
    end: int


@dataclass(frozen=True)
class Snapshot:
    digest: str
    spans: tuple


class PoemWords:
    api_version = 1
    format_id = 'vn_renpy_container:ddlc-poemwords'
    version = '1.0.0'

    @staticmethod
    def capture_config(config):
        captured = freeze(config, limit=1)
        if captured != {'variant': VARIANT}:
            fail('config', 'Select the explicit DDLC poem word-list variant')
        return captured

    @classmethod
    def validate_config(cls, config):
        cls.capture_config(config)

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES or raw.startswith(b'\xef\xbb\xbf'):
            fail('limit', 'Word list requires bounded UTF-8 bytes without a BOM')
        try:
            text = raw.decode('utf-8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Word list requires valid UTF-8') from error
        if '\r' in text.replace('\r\n', '') or any(
                unicodedata.category(char).startswith('C') and char not in '\r\n' for char in text):
            fail('encoding', 'Word list contains an unsupported binary control')
        lines = raw.splitlines(keepends=True)
        if len(lines) > MAX_ROWS:
            fail('limit', 'Word list exceeds the row budget')
        units, spans, offset = [], [], 0
        for number, line in enumerate(lines, 1):
            content = line[:-2] if line.endswith(b'\r\n') else line[:-1] if line.endswith(b'\n') else line
            if not content or content.startswith(b'#'):
                offset += len(line)
                continue
            pieces = content.split(b',')
            if len(pieces) != 4 or any(value not in (b'1', b'2', b'3') for value in pieces[1:]):
                fail('schema', 'Word-list row requires one word and three scores in 1..3', f'line-{number:06d}')
            word = pieces[0].decode('utf-8')
            if not valid_word(word):
                fail('word', 'Word-list source contains unsupported label syntax', f'line-{number:06d}')
            key = f'line-{number:06d}'
            units.append(Unit(key, word, order=len(units)))
            spans.append(Span(key, offset, offset + len(pieces[0])))
            offset += len(line)
        if not units:
            fail('schema', 'Word list has no editable words')
        return Document(self.format_id, raw, tuple(units), Snapshot(sha256(raw).hexdigest(), tuple(spans)))

    def render(self, document, translations, config):
        config = self.capture_config(config)
        values = freeze(translations, limit=MAX_ROWS)
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'Word-list export requires its original document')
        baseline = self.parse(document.raw, config)
        if (document.format_id != baseline.format_id or document.api_version != baseline.api_version
                or document.units != baseline.units or type(document.state) is not Snapshot
                or document.state != baseline.state or document.diagnostics != baseline.diagnostics):
            fail('snapshot', 'Word-list document or private state changed')
        units = {unit.key: unit for unit in baseline.units}
        if set(values) - units.keys():
            fail('unknown_key', 'Word-list replacement references an unknown row')
        for key, value in values.items():
            if not valid_word(value):
                fail('word', 'A translated word must be a nonempty plain label without formatting or separators', key)
        if not values:
            return baseline.raw
        result, cursor = bytearray(), 0
        for span in baseline.state.spans:
            result.extend(baseline.raw[cursor:span.start])
            replacement = values.get(span.key, units[span.key].source)
            result.extend(replacement.encode('utf-8'))
            cursor = span.end
            if len(result) > MAX_BYTES:
                fail('limit', 'Edited word list exceeds its output budget')
        result.extend(baseline.raw[cursor:])
        if len(result) > MAX_BYTES:
            fail('limit', 'Edited word list exceeds its output budget')
        output = bytes(result)
        verified = self.parse(output, config)
        if (len(verified.units) != len(baseline.units) or
                any(after.key != before.key or after.source != values.get(before.key, before.source)
                    for before, after in zip(baseline.units, verified.units))):
            fail('verification', 'Edited word list changed its row structure or word projection')
        return output
