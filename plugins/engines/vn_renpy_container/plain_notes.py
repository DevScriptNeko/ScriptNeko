"""Plain UTF-8 external story-note lines; no game text. GPL-3.0-only."""
from dataclasses import dataclass
from hashlib import sha256
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit
from .poemwords import freeze, fail

VARIANT = 'ddlc-plain-notes-utf8-v1'
MAX_BYTES = 256 * 1024
MAX_LINES = 4096
MAX_LINE = 4096


def valid_line(value):
    return (type(value) is str and 1 <= len(value) <= MAX_LINE and bool(value.strip())
            and all(not unicodedata.category(char).startswith('C')
                    and char not in ('\u2028', '\u2029') for char in value))


@dataclass(frozen=True)
class Span:
    key: str
    start: int
    end: int


@dataclass(frozen=True)
class Snapshot:
    digest: str
    spans: tuple


class PlainNotes:
    api_version = 1
    format_id = 'vn_renpy_container:ddlc-plain-notes'
    version = '1.0.0'

    @staticmethod
    def capture_config(config):
        captured = freeze(config, limit=1)
        if captured != {'variant': VARIANT}:
            fail('config', 'Select the explicit DDLC plain-note variant')
        return captured

    @classmethod
    def validate_config(cls, config):
        cls.capture_config(config)

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES or raw.startswith(b'\xef\xbb\xbf'):
            fail('limit', 'Plain notes require bounded UTF-8 bytes without a BOM')
        try:
            text = raw.decode('utf-8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Plain notes require UTF-8') from error
        if ('\r' in text.replace('\r\n', '') or any(
                unicodedata.category(char).startswith('C') and char not in '\r\n' for char in text)
                or '\u2028' in text or '\u2029' in text):
            fail('encoding', 'Plain notes contain unsupported control characters')
        lines = raw.splitlines(keepends=True)
        if len(lines) > MAX_LINES:
            fail('limit', 'Plain note exceeds the line budget')
        units, spans, offset = [], [], 0
        for number, line in enumerate(lines, 1):
            content = line[:-2] if line.endswith(b'\r\n') else line[:-1] if line.endswith(b'\n') else line
            value = content.decode('utf-8')
            if value.strip():
                if not valid_line(value):
                    fail('text', 'Plain note line exceeds its text bounds', f'line-{number:06d}')
                key = f'line-{number:06d}'
                units.append(Unit(key, value, order=len(units)))
                spans.append(Span(key, offset, offset + len(content)))
            offset += len(line)
        if not units:
            fail('schema', 'Plain note has no nonempty lines')
        return Document(self.format_id, raw, tuple(units), Snapshot(sha256(raw).hexdigest(), tuple(spans)))

    def render(self, document, translations, config):
        config = self.capture_config(config)
        values = freeze(translations, limit=MAX_LINES)
        if type(document) is not Document or type(document.raw) is not bytes:
            fail('snapshot', 'Plain note export requires its original document')
        original = self.parse(document.raw, config)
        if (document.format_id != original.format_id or document.api_version != original.api_version
                or document.units != original.units or type(document.state) is not Snapshot
                or document.state != original.state or document.diagnostics != original.diagnostics):
            fail('snapshot', 'Plain note document or private state changed')
        units = {unit.key: unit for unit in original.units}
        if set(values) - units.keys():
            fail('unknown_key', 'Plain note replacement references an unknown line')
        for key, value in values.items():
            if not valid_line(value):
                fail('text', 'A translated note line must be nonempty bounded text without line breaks', key)
        if not values:
            return original.raw
        output, cursor = bytearray(), 0
        for span in original.state.spans:
            output.extend(original.raw[cursor:span.start])
            output.extend(values.get(span.key, units[span.key].source).encode('utf-8'))
            cursor = span.end
            if len(output) > MAX_BYTES:
                fail('limit', 'Edited plain note exceeds the output budget')
        output.extend(original.raw[cursor:])
        if len(output) > MAX_BYTES:
            fail('limit', 'Edited plain note exceeds the output budget')
        result = bytes(output)
        fresh = self.parse(result, config)
        if (len(fresh.units) != len(original.units) or
                any(after.key != before.key or after.source != values.get(before.key, before.source)
                    for before, after in zip(original.units, fresh.units))):
            fail('verification', 'Edited plain note changed its line structure')
        return result
