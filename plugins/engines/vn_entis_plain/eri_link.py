# SPDX-License-Identifier: GPL-3.0-only
"""Lossless composition and rebasing for a plain ERI event image pair."""
from dataclasses import dataclass
import re

from PIL import Image, ImageChops

from .eri_gamma import decoded_pixels, encoded_pixels, envelope, fail
from .eri_two_frames import fields

REFERENCE = re.compile(r'(?:\A|\n)#reference-file\r?\n([A-Za-z0-9_-]+\.eri)(?:\r?\n|\Z)')


def reference_name(raw):
    if type(raw) is not bytes or len(raw) < 144:
        fail('layout', 'Expected a bounded original ERI reference')
    tag, start, size = next(fields(raw, 64, len(raw)))
    if tag != b'Header  ':
        fail('layout', 'ERI reference has no header')
    entries = [(offset, length) for label, offset, length in fields(raw, start, start + size) if label == b'descript']
    if len(entries) != 1 or entries[0][1] > 8192:
        fail('layout', 'Expected one bounded ERI reference description')
    offset, length = entries[0]
    data = raw[offset:offset + length]
    codec = 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf8'
    try:
        description = data.decode(codec).rstrip('\0')
    except UnicodeError:
        fail('layout', 'ERI reference description has invalid encoding')
    matches = REFERENCE.findall(description)
    if len(matches) != 1:
        fail('layout', 'An ERI variant requires one plain local base filename')
    return matches[0]


def geometry(layout):
    return layout.width, layout.height, layout.top_down, layout.channels


def transfer(base, overlay, *, subtract):
    if not len(base) or len(base) != len(overlay) or len(base) % 4:
        fail('geometry', 'ERI variant canvas differs from its base')
    operation = ImageChops.subtract_modulo if subtract else ImageChops.add_modulo
    result = bytearray(len(overlay))
    for start in range(0, len(overlay), 256 * 1024):
        end = min(start + 256 * 1024, len(overlay))
        size = ((end - start) // 4, 1)
        with (Image.frombytes('RGBA', size, overlay[start:end]) as target,
              Image.frombytes('RGBA', size, base[start:end]) as source,
              operation(target, source) as combined):
            result[start:end] = combined.tobytes()
    result[3::4] = overlay[3::4]
    return bytes(result)


@dataclass(frozen=True)
class EventLink:
    base_name: str
    native: bytes
    base_pixels: bytes
    residual: bytes

    @classmethod
    def open(cls, raw, base_name, base):
        base_layout = envelope(base, huffman=True)
        return cls.with_base_pixels(raw, base_name, base_layout, decoded_pixels(base, base_layout))

    @classmethod
    def with_base_pixels(cls, raw, base_name, base_layout, pixels):
        if reference_name(raw) != base_name:
            fail('reference', 'ERI variant does not point to its supplied base')
        layout = envelope(raw, huffman=True, allow_reference=True)
        if geometry(layout) != geometry(base_layout) or layout.channels != 3:
            fail('geometry', 'ERI event variant requires a matching opaque base canvas')
        return cls(base_name, raw, pixels, decoded_pixels(raw, layout))

    @property
    def pixels(self):
        return transfer(self.base_pixels, self.residual, subtract=False)

    def render(self, target, *, new_base=None):
        replacement = None
        if new_base is not None:
            layout = envelope(new_base, huffman=True)
            replacement = layout, decoded_pixels(new_base, layout)
        return self.render_with_base_pixels(target, replacement)

    def render_with_base_pixels(self, target, replacement):
        layout = envelope(self.native, huffman=True, allow_reference=True)
        if type(target) is not bytes or len(target) != len(self.base_pixels) or target[3::4].count(255) != layout.width * layout.height:
            fail('geometry', 'Replacement must keep the original opaque ERI canvas')
        base = self.base_pixels
        if replacement is not None:
            replacement_layout, base = replacement
            if geometry(layout) != geometry(replacement_layout):
                fail('geometry', 'Rebased ERI variant requires the same base geometry')
        residual = transfer(base, target, subtract=True)
        if residual == self.residual:
            return self.native
        updated = encoded_pixels(self.native, layout, residual, allow_reference=True)
        if reference_name(updated) != self.base_name:
            fail('verify', 'Rebuilt ERI variant lost the native base link')
        return updated
