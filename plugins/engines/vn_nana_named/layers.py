# SPDX-License-Identifier: GPL-3.0-only
"""Nanairo additional AKB layouts and an ARC writer with relocated indexed messages."""
import struct

from plugins.vn_silky_nana import plugin as base
from .indexed import IndexedScenario, MES

check = base.require


def extra(raw):
    check(type(raw) is bytes and 32 <= len(raw) <= base.LIMIT)
    tag, w, h, flags, color, x, y, right, bottom = struct.unpack_from('<4sHHIIiiii', raw)
    check(tag == b'AKB ')
    if len(raw) == 32:
        check((w, h) == (1280, 720) and flags == 0xc00000ff and color >> 24 == 255
              and (x, y, right, bottom) == (0, 0, 0, 0))
        return 'solid'
    if flags == 0:
        check((w, h) == (1280, 720) and (color, x, y, right, bottom) == (0, 0, 0, w, h))
        return 'bgrx'
    return None


def bgra(raw):
    # Reuse the qualified four-channel delta layout without interpreting
    # the fourth byte of an opaque image as transparency.
    return raw[:8] + struct.pack('<I', 0x80000000) + raw[12:]


def opaque(raw):
    return raw[:8] + bytes(4) + raw[12:]


class Layer(base.Image):
    codec_id = 'vn_nana_named:layer'

    def decode(self, raw, config):
        self.validate_config(config)
        kind = extra(raw)
        if not kind:
            return super().decode(raw, config)
        if kind == 'solid':
            rgba = raw[12:15][::-1] + b'\xff'
            rgba *= 1280*720
        else:
            rgba = bytearray(base.pixels(bgra(raw)))
            rgba[3::4] = b'\xff'*(1280*720)
        png = base.encode_rgba_png(1280, 720, bytes(rgba))
        return base.ImageDocument(self.codec_id, raw, (base.ImageFrame('rect', png, 1280, 720),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        check(type(document) is base.ImageDocument)
        kind = extra(document.raw)
        if not kind:
            return super().encode(document, replacements, config)
        check(document == self.decode(document.raw, config))
        check(isinstance(replacements, base.Mapping) and set(replacements) <= {'rect'})
        if not replacements:
            return document.raw
        w, h, rgba = base.decode_png_rgba(replacements['rect'])
        check((w, h) == (1280, 720) and rgba[3::4] == b'\xff'*(w*h))
        if kind == 'solid':
            # Solid fields have no rectangle payload. Only the RGB fill can change.
            check(rgba == rgba[:4]*(w*h))
            return document.raw[:12] + rgba[:3][::-1] + document.raw[15:]
        preserved = bgra(document.raw)
        data = bytearray(rgba)
        data[3::4] = base.pixels(preserved)[3::4]
        inner = base.Image()
        modified = inner.encode(inner.decode(preserved, config),
                                {'rect': base.encode_rgba_png(w, h, bytes(data))}, config)
        return opaque(modified)


class IndexedArchive(base.Archive):
    codec_id = 'vn_nana_named:indexed-arc'

    def prepare(self, art, old, new):
        if art:
            if extra(old):
                layer = Layer()
                doc = layer.decode(old, base.AKB)
                edit = layer.decode(new, base.AKB)
                check(layer.encode(doc, {'rect': edit.frames[0].png}, base.AKB) == new)
                return new
            return super().prepare(art, old, new)
        codec = IndexedScenario()
        before = codec.parse(old, MES)
        after = codec.parse(new, MES)
        changes = {u.key: u.source for u in after.units}
        check(codec.render(before, changes, MES) == new)
        packed = base.pack(new)
        check(len(packed) <= base.LIMIT and base.unpack(packed, len(new)) == new)
        return packed
