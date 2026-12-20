"""LIN2 UTF16 literal rows with strictly equal-byte replacement.

Facts reviewed from AdmiralCurtiss/HyoutaTools LIN/LIN.cs, pin
fe3d23dd0094c20ecee7e078d27e015a1fbf0d32, repository MIT license.
Only opcode 0x02's ordinal text references are established there. Unknown
instructions may use other addresses, so this writer NEVER relocates bytes.
No upstream implementation, opcode table, game text or character names copied.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

VARIANT = 'lin2-utf16-fixed-bytes-v1'
TERMINAL_VARIANT = 'lin2-utf16-terminal-fixed-bytes-v1'
MAX_BYTES = 64 * 1024**2
MAX_ROWS = 65535
MAX_TEXT = 1000000
MAX_PADDING = 4096
_ASCII_PUNCTUATION = frozenset(' .,!?;:\'"()-')


def _fail(code, message):
    raise FormatError(code, message)


def _plain(text):
    """A conservative literal alphabet, not an opcode or markup interpreter."""
    for char in text:
        category = unicodedata.category(char)
        if ord(char) < 128:
            if not (char.isalnum() or char in _ASCII_PUNCTUATION):
                return False
        elif category[0] not in ('L', 'M', 'N', 'P') and category != 'Zs':
            return False
    return True


@dataclass(frozen=True)
class _Snapshot:
    digest: bytes
    variant: str
    units: tuple
    spans: tuple
    row_count: int
    opaque_rows: int


class Lin2FixedText:
    api_version = 1
    format_id = 'vn_agar:lin2-fixed-text'
    version = '1.1.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def check(self):
        if self.cancellation:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or config['variant'] not in (VARIANT, TERMINAL_VARIANT)):
            _fail('config', 'LIN requires its explicit UTF16 equal-byte text-table variant')

    def parse(self, raw, config):
        self.validate_config(config)
        variant = config['variant']
        self.check()
        if type(raw) is not bytes or not 24 <= len(raw) <= MAX_BYTES:
            _fail('limit', 'LIN source lies outside its supported byte budget')
        kind, header_size, text_at, declared_size = struct.unpack_from('<4I', raw)
        if kind != 2 or header_size != 16 or declared_size != len(raw):
            _fail('variant', 'LIN requires type2, header16 and an exact physical file length')
        if text_at % 4 or not 16 <= text_at <= len(raw) - 8:
            _fail('bounds', 'LIN text directory lies outside its declared extent')
        count = struct.unpack_from('<I', raw, text_at)[0]
        minimum_count = 0 if variant == TERMINAL_VARIANT else 1
        if not minimum_count <= count <= MAX_ROWS or text_at + 8 + count * 4 > len(raw):
            _fail('limit', 'LIN text count exceeds its bounded directory')
        offsets = struct.unpack_from('<' + 'I' * count, raw, text_at + 4)
        extent = len(raw) - text_at
        terminal = struct.unpack_from('<I', raw, text_at + 4 + count * 4)[0]
        if variant == VARIANT:
            if terminal != 0:
                _fail('variant', 'LIN selected zero-terminal-slot layout requires an unchanged zero slot')
            records_end = extent
        else:
            if (not 8 + count * 4 <= terminal <= extent or terminal % 2 or len(raw) % 4
                    or extent - terminal not in (0, 2) or any(raw[text_at + terminal:])):
                _fail('variant', 'LIN real terminal pointer requires its exact zero alignment layout')
            if count == 0 and (terminal != 8 or extent != 8):
                _fail('variant', 'LIN empty text table requires an exact terminal8 layout')
            records_end = terminal
        if count and offsets[0] != 8 + count * 4:
            _fail('variant', 'LIN first text offset does not match the selected directory layout')
        if count and (offsets[-1] >= records_end or any(a >= b for a, b in zip(offsets, offsets[1:]))):
            _fail('bounds', 'LIN text offsets are outside their native extent or order')
        units, spans, opaque = [], [], 0
        for ordinal, (begin, end) in enumerate(zip(offsets, (*offsets[1:], records_end))):
            self.check()
            record = raw[text_at + begin:text_at + end]
            if len(record) < 4 or len(record) % 2 or record[:2] != b'\xff\xfe':
                _fail('encoding', 'LIN text records require an intact UTF16LE BOM and even byte extent')
            terminal = None
            for at in range(2, len(record), 2):
                if not at % 8192:
                    self.check()
                if record[at:at + 2] == b'\0\0':
                    terminal = at
                    break
            if terminal is None or len(record) - terminal - 2 > MAX_PADDING or any(record[terminal + 2:]):
                _fail('variant', 'LIN record requires a NUL terminator and bounded zero padding')
            if terminal - 2 > MAX_TEXT * 4:
                _fail('limit', 'LIN string exceeds its UTF16 byte budget')
            try:
                text = record[2:terminal].decode('utf-16-le', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'LIN record contains invalid UTF16LE') from error
            if len(text) > MAX_TEXT:
                _fail('limit', 'LIN string exceeds its character budget')
            # Native boundary line breaks stay outside the editable byte span.
            # Internal controls/markup are unassessed and keep the whole row opaque.
            leading = len(text) - len(text.lstrip('\r\n'))
            trailing = len(text.rstrip('\r\n'))
            literal = text[leading:trailing]
            if literal and _plain(literal):
                key = f'row-{ordinal:06d}'
                units.append(Unit(key, literal, order=len(units)))
                spans.append((key, text_at + begin + 2 + leading * 2, len(literal.encode('utf-16-le'))))
            else:
                opaque += 1
        units = tuple(units)
        snapshot = _Snapshot(sha256(raw).digest(), variant, units, tuple(spans), count, opaque)
        return Document(self.format_id, raw, units, snapshot)

    def render(self, document, translations, config):
        self.validate_config(config)
        self.check()
        state = getattr(document, 'state', None)
        if (type(document) is not Document or document.format_id != self.format_id
                or type(state) is not _Snapshot or state.variant != config['variant']
                or document.api_version != 1 or document.units is not state.units
                or type(document.raw) is not bytes or type(state.spans) is not tuple
                or type(state.row_count) is not int or type(state.opaque_rows) is not int
                or any(type(span) is not tuple or len(span) != 3 or type(span[0]) is not str
                       or type(span[1]) is not int or type(span[2]) is not int for span in state.spans)):
            _fail('snapshot', 'LIN document no longer matches its original parsed snapshot')
        if sha256(document.raw).digest() != state.digest:
            _fail('conflict', 'LIN native bytes changed after parsing')
        canonical = self.parse(document.raw, config)
        if state != canonical.state:
            _fail('snapshot', 'LIN derived spans no longer match the canonical native text table')
        if not isinstance(translations, Mapping):
            _fail('contract', 'LIN translations must be a unit mapping')
        spans = {key: (at, length) for key, at, length in state.spans}
        if any(key not in spans for key in translations):
            _fail('unknown_key', 'LIN replacement refers to an absent or opaque text row')
        edits = []
        for key, target in translations.items():
            self.check()
            if type(target) is not str or len(target) > MAX_TEXT or not _plain(target):
                _fail('text', 'LIN equal-byte edits admit only the documented conservative literal alphabet')
            try:
                encoded = target.encode('utf-16-le', errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding', 'LIN replacement is not valid UTF16LE') from error
            at, length = spans[key]
            if len(encoded) != length:
                _fail('length', 'LIN replacement must keep its exact UTF16 byte length; relocation is unsupported')
            if encoded != document.raw[at:at + length]:
                edits.append((at, encoded))
        if not edits:
            return document.raw
        output = bytearray(document.raw)
        for at, encoded in edits:
            self.check()
            output[at:at + len(encoded)] = encoded
        self.check()
        return bytes(output)
