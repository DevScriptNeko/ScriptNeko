# SPDX-License-Identifier: GPL-3.0-only
"""Six fixed-size nested DR2 TGA slots, including their original PAK padding.

The four immutable layouts below qualify six occurrences (two duplicate
pairs). Headers, palettes, RLE packet boundaries, footers and padding never
change. The caller selects the nested slot; the same layout remains valid
when reopening and editing a previously exported WAD.
"""
from hashlib import sha256
from struct import Struct

from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png


_HEADER = Struct('<BBBHHBHHHHBB')
_FOOTER = bytes(8) + b'TRUEVISION-XFILE.\0'
# length -> header+palette size, zero padding, header+palette hash,
#           RLE packet header hash in native scan order (if compressed)
_LAYOUTS = {
    82992: (18, 4, '358c49665698f21b12afd15bb8f6eb4fa0b9020fdec853d708553e6f719147ef', None),
    1296: (786, 0, 'a68d67ee6667e3cdc5a5a00afc23f49dfe8b5b3697f7637b545c3a7b0c55c5bf', None),
    384241: (1046, 0, '898fb1594bfe233d0dd26be3d8567f58412fd431a49da07832de8a9b7e7dbe78',
             'af896a6353908c5b6f246f58b516af16cbcfd0aaba1e02b21bc4b9a0f887957c'),
    20736: (18, 10, 'f4c45e7d8536fd210925113750ac131b5faa82236cb3e333aee71f3e611fa27b',
            '55701bd321102ead50585b2fabfa89304a7f23436922d76aeeb8c239a9e9b0d5'),
}


def matches(raw):
    """Cheap immutable envelope check. decode and encode also verify the packet map."""
    if type(raw) is not bytes or len(raw) not in _LAYOUTS:
        return False
    start, pad, digest, _ = _LAYOUTS[len(raw)]
    return raw.endswith(_FOOTER + bytes(pad)) and sha256(raw[:start]).hexdigest() == digest


def _require(ok, message='Expected a verified DR2 special TGA slot'):
    if not ok:
        raise GameAssetError('variant', message)


def _packets(raw, start, end, width, height, step, digest):
    pos, pixel = start, 0
    headers = bytearray()
    while pos < end:
        control = raw[pos]
        pos += 1
        headers.append(control)
        count = (control & 127) + 1
        size = step if control & 128 else count * step
        _require(pixel + count <= width * height and pixel % width + count <= width and pos + size <= end)
        yield pos, size, pixel * step, count * step
        pos += size
        pixel += count
    _require(pos == end and pixel == width * height and sha256(headers).hexdigest() == digest)


def _layout(raw):
    _require(matches(raw))
    start, pad, _, digest = _LAYOUTS[len(raw)]
    end = len(raw) - len(_FOOTER) - pad
    _, _, _, _, count, bits, _, _, w, h, depth, flags = _HEADER.unpack_from(raw)
    step = depth // 8
    palette = ()
    if count:
        # The 960x544 header reserves 257 BGRA entries. The last one is
        # unaddressable by an 8-bit index and remains inside the pinned prefix.
        stride = bits // 8
        palette = tuple(bytes((raw[p+2], raw[p+1], raw[p], raw[p+3] if stride == 4 else 255))
                        for p in range(18, 18 + 256 * stride, stride))
    if digest:
        decoded = bytearray()
        for pos, size, _, total in _packets(raw, start, end, w, h, step, digest):
            decoded.extend(raw[pos:pos+size] * (total // size))
        pixels = bytes(decoded)
    else:
        pixels = raw[start:end]
    _require(len(pixels) == w * h * step)
    if step == 4 and not flags:
        _require(pixels[3::4] == b'\xff' * (w * h))
    return w, h, palette, pixels, start, end, digest, flags


def _flip(pixels, w, h):
    stride = 4 * w
    return b''.join(pixels[i:i+stride] for i in range((h-1)*stride, -1, -stride))


def _swap(pixels):
    result = bytearray(pixels)
    result[0::4] = pixels[2::4]
    result[2::4] = pixels[0::4]
    return bytes(result)


def _png(w, h, palette, pixels):
    if palette:
        rgba = bytearray(w * h * 4)
        for channel in range(4):
            rgba[channel::4] = pixels.translate(bytes(c[channel] for c in palette))
    else:
        rgba = _swap(pixels)
    return encode_rgba_png(w, h, _flip(rgba, w, h))


def decode(raw):
    return _png(*_layout(raw)[:4])


def encode(raw, png):
    w, h, palette, before, start, end, digest, flags = _layout(raw)
    _require(type(png) is bytes, 'Expected a PNG byte string')
    x, y, rgba = decode_png_rgba(png)
    _require((x, y) == (w, h), 'Keep the original DR2 TGA dimensions')
    pixels = _flip(rgba, w, h)
    if palette:
        indices = bytearray(before)
        lookup = {}
        for index, color in enumerate(palette):
            lookup.setdefault(color, index)
        for i, original in enumerate(before):
            value = pixels[4*i:4*i+4]
            if value != palette[original]:
                _require(value in lookup, 'Use only colors in the original DR2 palette')
                indices[i] = lookup[value]
        after = bytes(indices)
    else:
        _require(flags or pixels[3::4] == before[3::4], 'Keep the original opaque padding channel')
        after = _swap(pixels)
    if after == before:
        return raw
    if not digest:
        return raw[:start] + after + raw[end:]
    out = bytearray(raw)
    for pos, size, offset, total in _packets(raw, start, end, w, h, 1 if palette else 4, digest):
        segment = after[offset:offset+size]
        if size != total:
            _require(segment * (total // size) == after[offset:offset+total],
                     'Keep a uniform color throughout each original DR2 TGA run')
        out[pos:pos+size] = segment
    return bytes(out)


def sample(raw):
    """Return a changed PNG whose pixels obey all original packet constraints."""
    w, h, palette, before = _layout(raw)[:4]
    if len(raw) == 1296 and max(before) >= 254:
        # Swap the two unique light shades. The remaining 254 entries are
        # identical black, so preserve their individual indices in this probe.
        after = before.translate(bytes(range(254)) + bytes((255, 254)))
    elif palette:
        first = palette[0]
        other = next(i for i, color in enumerate(palette) if color != first)
        after = before.translate(bytes(other if c == first else 0 for c in palette))
    else:
        pixels = bytearray(before)
        pixels[2::4] = before[2::4].translate(bytes(range(255, -1, -1)))
        after = bytes(pixels)
    return _png(w, h, palette, after)
