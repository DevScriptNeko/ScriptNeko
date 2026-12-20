"""Independent bounded GMDv2 label32/bucket64 plain UTF-8 subset.

No XOR, keys, glyph tables or upstream implementation is incorporated.
Angle-delimited controls are retained verbatim without evaluating them.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import re
import struct

from scriptneko.sdk import Cancellation, Diagnostic, Document, FormatError, Unit

VARIANT = 'gmd2-le-label32-bucket64-plain-v1'
HEADER_SIZE, ENTRY_SIZE, BUCKET_SIZE = 40, 32, 2048
MAX_BYTES = 16 * 1024**2
MAX_UNITS = 100000
MAX_UNIT_BYTES = 1024**2
_ANGLE = re.compile(r'<[^<>]+>')


def _fail(code, message):
    raise FormatError(code, message)


def _utf8(value):
    try:
        text = value.decode('utf-8', 'strict')
    except UnicodeError:
        raise FormatError('encoding', 'GMD requires already plain strict UTF-8; transformed data is unsupported') from None
    if any(ord(char) < 32 and char not in '\t\n\r' for char in text):
        _fail('encoding', 'GMD contains unsupported binary control characters')
    return text


def _controls(text):
    """Retain raw delimiters only; no command names, arguments or semantics."""
    tokens, previous = [], 0
    for match in _ANGLE.finditer(text):
        if any(char in text[previous:match.start()] for char in '<>') or not match[0][1:-1].strip(' '):
            return None
        tokens.append(match[0])
        previous = match.end()
    if any(char in text[previous:] for char in '<>'):
        return None
    return tuple(tokens)


def _editable(text, controls):
    return controls is not None and bool(_ANGLE.sub('', text).strip())


@dataclass(frozen=True)
class _Snapshot:
    digest: str
    start: int
    spans: tuple


class PlainGmd2:
    api_version = 1
    format_id = 'vn_mt_gmd:plain'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    def validate_config(self, config):
        if not isinstance(config, Mapping) or set(config) != {'variant'} or config['variant'] != VARIANT:
            _fail('config', 'Select the explicit LE label32/bucket64 plain GMDv2 variant')

    def parse(self, raw, config):
        self.validate_config(config)
        self.cancellation.check()
        if type(raw) is not bytes or not HEADER_SIZE <= len(raw) <= MAX_BYTES:
            _fail('limit', 'GMD requires 40 bytes to 16 MiB')
        magic, version, _language, _opaque, labels, sections, label_size, text_size, name_size = struct.unpack_from('<4sIIQiiiii', raw)
        if magic != b'GMD\0' or version != 0x10302:
            _fail('variant', 'Only plain little-endian GMD v2 is supported')
        if (not 1 <= sections <= MAX_UNITS or not 0 <= labels <= sections
                or min(label_size, text_size, name_size) < 0):
            _fail('limit', 'GMD header counts exceed the explicit variant budgets')
        name_end = HEADER_SIZE + name_size
        entry_start = name_end + 1
        bucket_start = entry_start + labels * ENTRY_SIZE
        label_start = bucket_start + (BUCKET_SIZE if labels else 0)
        text_start = label_start + label_size
        if text_start + text_size != len(raw) or text_size < sections or name_end >= len(raw):
            _fail('layout', 'GMD lengths do not match the label32/bucket64 variant exactly')
        if raw[name_end] != 0 or b'\0' in raw[HEADER_SIZE:name_end]:
            _fail('name', 'GMD name must have its declared NUL terminator')
        _utf8(raw[HEADER_SIZE:name_end])
        section_ids = set()
        for slot in range(labels):
            self.cancellation.check()
            section, _hash1, _hash2, _padding, offset, link = struct.unpack_from('<iIIIqq', raw, entry_start + slot * ENTRY_SIZE)
            if (not 0 <= section < sections or section in section_ids
                    or not 0 <= offset < label_size or not -1 <= link < labels):
                _fail('label', 'GMD label references are invalid or duplicated')
            section_ids.add(section)
            stop = raw.find(b'\0', label_start + offset, text_start)
            if stop < 0:
                _fail('label', 'GMD label is not terminated inside its declared pool')
            _utf8(raw[label_start + offset:stop])
        if labels:
            for (reference,) in struct.iter_unpack('<q', raw[bucket_start:label_start]):
                self.cancellation.check()
                if not -1 <= reference < labels:
                    _fail('label', 'GMD bucket points outside its label directory')
        # The reviewed source's plain branch requires a terminal NUL. There is
        # no separate plain flag. Require the entire untouched section block
        # to satisfy its counts, terminators and UTF-8 as independent checks.
        if raw[-1] != 0:
            _fail('not_plain', 'GMD is not the source-documented terminal-NUL plain branch')
        values = raw[text_start:].split(b'\0')
        if len(values) != sections + 1 or values[-1] != b'':
            _fail('section', 'GMD NUL section count does not match its header')
        units, spans, diagnostics = [], [], []
        position = text_start
        for index, value in enumerate(values[:-1]):
            self.cancellation.check()
            if len(value) > MAX_UNIT_BYTES:
                _fail('limit', 'GMD section exceeds 1 MiB')
            text = _utf8(value)
            key = f'section-{index:06d}'
            controls = _controls(text)
            spans.append((key, position, position + len(value), controls))
            if _editable(text, controls):
                units.append(Unit(key=key, source=text, order=index))
            else:
                code = 'unsupported_markup' if controls is None else 'non_dialogue'
                diagnostics.append(Diagnostic(code, 'Section retained without an editable dialogue unit', key, 'info'))
            position += len(value) + 1
        state = _Snapshot(sha256(raw).hexdigest(), text_start, tuple(spans))
        return Document(self.format_id, raw, tuple(units), state, tuple(diagnostics))

    def render(self, document, translations, config):
        self.validate_config(config)
        if type(document) is not Document or type(document.raw) is not bytes:
            _fail('snapshot', 'GMD requires its original document snapshot')
        checked = self.parse(document.raw, config)
        if (document.format_id != self.format_id or document.api_version != 1 or document.units != checked.units
                or type(document.state) is not _Snapshot or document.state != checked.state
                or document.diagnostics != checked.diagnostics or not isinstance(translations, Mapping)):
            _fail('snapshot', 'GMD snapshot or selected variant changed')
        known = {unit.key: unit.source for unit in checked.units}
        if any(type(key) is not str or key not in known for key in translations):
            _fail('unknown_key', 'GMD translation does not name an editable section')
        changed, projected = {}, len(document.raw)
        for key, _start, _end, controls in checked.state.spans:
            self.cancellation.check()
            if key not in translations:
                continue
            requested = translations[key]
            if type(requested) is not str or len(requested) > MAX_UNIT_BYTES or '\0' in requested:
                _fail('text', 'GMD translations require bounded text without NUL')
            # An explicit empty target removes visible text, retaining all raw
            # controls. The physical NUL section remains, so later stable keys
            # do not move even though extraction omits this non-dialogue unit.
            text = ''.join(controls) if requested == '' else requested
            if _controls(text) != controls or (requested != '' and not _editable(text, controls)):
                _fail('control', 'GMD translations must retain raw control tokens; use an empty target to clear dialogue')
            try:
                encoded = text.encode('utf-8', 'strict')
            except UnicodeError:
                raise FormatError('encoding', 'GMD translation requires valid Unicode') from None
            _utf8(encoded)
            if len(encoded) > MAX_UNIT_BYTES:
                _fail('limit', 'GMD translated section exceeds 1 MiB')
            if text != known[key]:
                changed[key] = encoded
                projected += len(encoded) - len(known[key].encode('utf-8'))
        if projected > MAX_BYTES:
            _fail('limit', 'GMD translated file exceeds 16 MiB')
        if not changed:
            return document.raw
        result = bytearray(document.raw[:checked.state.start])
        for key, start, end, _controls_value in checked.state.spans:
            self.cancellation.check()
            result.extend(changed.get(key, document.raw[start:end]))
            result.append(0)
        struct.pack_into('<i', result, 32, len(result) - checked.state.start)
        output = bytes(result)
        reparsed = self.parse(output, config)
        expected = [(unit.key, translations.get(unit.key, unit.source)) for unit in checked.units
                    if translations.get(unit.key, unit.source) != '']
        if [(unit.key, unit.source) for unit in reparsed.units] != expected:
            _fail('structure', 'GMD translation changed the editable section structure')
        return output
