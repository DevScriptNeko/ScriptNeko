# SPDX-License-Identifier: GPL-3.0-only
"""Separate views and experimental frame edits for two reviewed Marco AJPM-A sequences.

Packet-layout and predictor reference: xmoezzz/amv_decoder 0.2.0, MPL-2.0
https://github.com/xmoezzz/amv_decoder/tree/9f5da0194b9dc4d4e45313243e9eb05a8e040104
The byte plane is a separate signal. No opacity or composition rule is assumed.
"""
import struct
import zlib
from dataclasses import dataclass
from functools import lru_cache
from hashlib import sha256
from io import BytesIO
from types import MappingProxyType

from PIL import Image
from scriptneko.sdk import GameAssetError, decode_png_rgba, encode_rgba_png

from . import nora_atlas as jpeg


@dataclass(frozen=True)
class _Record:
    digest: str
    size: int
    count: int
    timing: int
    width: int = 1920
    height: int = 1080


STOCK = MappingProxyType({
    328: _Record('49799ebe481ca9860a2646add417fae08c1073f47ae08cb470d5862d96d9734f', 16699952, 30, 60),
    329: _Record('1d9f38c408e904dff02f5e0af1a1fd08c8fce2b28ef40e8607f9b9574d6cbf4a', 872936, 3, 120),
})


def _check(ok):
    if not ok:
        raise GameAssetError('layout', 'Expected the reviewed AJPM-A layout and complete frame data')


def _packet(raw, member, frame):
    _check(type(member) is int and member in STOCK)
    expected = STOCK[member]
    _check(type(frame) is int and 0 <= frame < expected.count and type(raw) is bytes
           and len(raw) == expected.size and sha256(raw).hexdigest() == expected.digest)
    return _layout(raw, expected, frame)


def _layout(raw, expected, frame):
    _check(type(raw) is bytes and 168 < len(raw) <= 32 * 1024**2)
    signature, size, revision, start, _, count, a, b, w, h, attr = struct.unpack_from('<4s7IHHI', raw)
    _check(signature == b'AJPM' and size == len(raw) and revision == 0 and start == 168 and attr == 2
           and (a, b) == (1, expected.timing) and count == expected.count and count <= 30
           and (w, h) == (expected.width, expected.height) and 0 < w <= 1920 and 0 < h <= 1080
           and w % 16 == 0 and min(raw[40:start]) > 0)
    padded = (h + 15) & ~15
    packet = None
    spans = []
    for i in range(count):
        _check(start + 24 <= len(raw))
        tag, length, seq, x, y, sw, sh, plane = struct.unpack_from('<4sIIhhHHI', raw, start)
        stop = start + 8 + length
        _check(tag == b'FRAM' and seq == i and (x, y, sw, sh) == (0, 0, w, padded)
               and 0 < plane < length - 16 and stop <= len(raw) and stop % 4 == 0)
        spans.append((start, stop))
        if i == frame:
            split = start + 24 + plane
            packet = raw[start + 24:split], raw[split:stop]
        start = stop
    _check(start == len(raw))
    if frame is None:
        return spans
    _check(packet is not None)
    return w, h, padded, packet


def _plane(data, size):
    try:
        stream = zlib.decompressobj()
        out = stream.decompress(data, size + 1)
    except zlib.error:
        raise GameAssetError('image', 'Invalid AJPM byte plane') from None
    _check(len(out) == size and stream.eof and not stream.unused_data and not stream.unconsumed_tail)
    return out


@lru_cache(maxsize=2)
def _shell(w, padded, q):
    """Use the host JPEG writer only to obtain standard headers, never to requantize the source."""
    quant = {0: list(q[:64]), 1: list(q[64:])}
    with Image.new('RGB', (w, padded)) as blank, BytesIO() as tmp:
        blank.save(tmp, 'JPEG', qtables=quant, subsampling=2, optimize=False, progressive=False)
        buf = tmp.getvalue()
    offset = buf.find(b'\xff\xc4')
    start = buf.find(jpeg._SOS, offset)
    _check(0 < offset < start and sha256(buf[offset:start]).hexdigest() == jpeg._DHT)
    with Image.open(BytesIO(buf)) as image:
        _check(image.quantization == quant and image.layer == [(1, 2, 2, 0), (2, 1, 1, 1), (3, 1, 1, 1)])
    return buf[:start + len(jpeg._SOS)], jpeg._tables(buf[offset:start])


def _to_jpeg(raw, w, padded, q):
    """Translate the two DC predictors and rearrange quantized blocks; no pixel re-encoding."""
    prefix, (tables, codes) = _shell(w, padded, q)
    source = jpeg._Reader(raw, tables)
    output = jpeg._Writer(codes)
    for _ in range((w // 16) * (padded // 16)):
        # Both chroma blocks share a DC predictor in AJPM.
        cb, cr = source.block(1), source.block(1)
        for _ in range(4):
            output.block(0, *source.block(0))
        output.block(1, *cb)
        output.block(2, *cr)
    rest = source.limit - source.pos
    _check(0 <= rest < 32 and int.from_bytes(raw[-4:], 'big') & ((1 << rest) - 1) == 0)
    return prefix + output.finish() + b'\xff\xd9'


def _preview(w, height, image):
    with image.crop((0, 0, w, height)) as cropped, cropped.convert('RGBA') as rgba:
        pixels = rgba.tobytes()
    png = encode_rgba_png(w, height, pixels)
    _check(decode_png_rgba(png) == (w, height, pixels))
    return png


def views(raw, member, frame):
    """Return two independent opaque PNGs: color DCT preview and grayscale byte plane."""
    w, h, padded, (zdata, color) = _packet(raw, member, frame)
    return _views(raw, w, h, padded, zdata, color)


def _views(raw, w, h, padded, zdata, color):
    plane = _plane(zdata, w * padded)
    _check(not any(plane[w*h:]))
    try:
        data = _to_jpeg(color, w, padded, raw[40:168])
        with Image.open(BytesIO(data)) as image:
            _check(image.format == 'JPEG' and image.size == (w, padded))
            rgb = _preview(w, h, image)
        with Image.frombytes('L', (w, padded), plane) as image:
            gray = _preview(w, h, image)
        return rgb, gray
    except (OSError, ValueError, IndexError, struct.error, Image.DecompressionBombError):
        raise GameAssetError('image', 'Unsupported AJPM frame or local JPEG implementation') from None


def _source(raw, member):
    _check(type(member) is int and member in STOCK)
    expected = STOCK[member]
    _check(type(raw) is bytes and len(raw) == expected.size and sha256(raw).hexdigest() == expected.digest)
    return expected


def _png(png, w, h):
    _check(type(png) is bytes and 24 <= len(png) <= 16 * 1024**2
           and struct.unpack_from('>II', png, 16) == (w, h))
    width, height, rgba = decode_png_rgba(png)
    _check((width, height) == (w, h) and min(rgba[3::4]) == 255)
    return rgba


def _finish(sink, plane_size):
    if sink.count:
        sink.data.append(sink.pending << (8 - sink.count))
    sink.data.extend(bytes((-plane_size - len(sink.data)) % 4))
    return bytes(sink.data)


def _merge_colors(color, w, padded, q, zlength, rgb, dirty):
    # Re-encode only touched 16x16 MCUs. For every other block keep the
    # quantized coefficients exactly, including AC order and zero runs.
    prefix, (tables, codes) = _shell(w, padded, q)
    with BytesIO() as tmp:
        rgb.save(tmp, 'JPEG', qtables={0: list(q[:64]), 1: list(q[64:])},
                 subsampling=2, optimize=False, progressive=False)
        buf = tmp.getvalue()
    _check(buf.startswith(prefix) and buf.endswith(b'\xff\xd9'))
    scan = buf[len(prefix):-2].replace(b'\xff\x00', b'\xff')
    original = jpeg._Reader(color, tables)
    updated = jpeg._Reader(scan, tables)
    output = jpeg._Writer(codes)
    changed = False
    for use in dirty:
        luma = [updated.block(0) for _ in range(4)]
        blocks = [updated.block(1), updated.block(2), *luma]
        for c, block in zip((1, 1, 0, 0, 0, 0), blocks, strict=True):
            old = original.block(c)
            if use and block != old:
                changed = True
            output.block(c, *(block if use else old))
    updated.finish()
    _check(changed and 0 <= original.limit - original.pos < 32)
    return _finish(output, zlength)


def _color(color, w, h, padded, q, zlength, pixels):
    from PIL import ImageChops
    data = _to_jpeg(color, w, padded, q)
    with (Image.open(BytesIO(data)) as original,
          Image.frombytes('RGBA', (w, h), pixels) as rgba, rgba.convert('RGB') as replacement,
          original.copy() as full):
        full.paste(replacement, (0, 0))
        with ImageChops.difference(original, full) as diff:
            if diff.getbbox() is None:
                return None
            # One bit per MCU, even a one-level difference counts.
            with diff.point(([0] + [255] * 255) * 3) as mask, mask.reduce(16) as reduced:
                values = reduced.tobytes()
                dirty = [any(values[i:i+3]) for i in range(0, len(values), 3)]
        _check(len(dirty) == w * padded // 256 and any(dirty))
        result = _merge_colors(color, w, padded, q, zlength, full, dirty)
        with Image.open(BytesIO(_to_jpeg(result, w, padded, q))) as check:
            _check(check.crop((0, 0, w, h)).tobytes() != original.crop((0, 0, w, h)).tobytes())
        return result


def _change(raw, expected, frame, pair):
    w, h, padded, (zdata, color) = _layout(raw, expected, frame)
    _check(type(pair) is tuple and len(pair) == 2 and any(p is not None for p in pair))
    rgb, gray = pair
    old_plane = _plane(zdata, w * padded)
    _check(not any(old_plane[w*h:]))
    z = zdata
    if gray is not None:
        pixels = _png(gray, w, h)
        plane = pixels[0::4]
        _check(plane == pixels[1::4] == pixels[2::4])
        if plane != old_plane[:w*h]:
            z = zlib.compress(plane + old_plane[w*h:], 9)
    q = raw[40:168]
    edited = None if rgb is None else _color(color, w, h, padded, q, len(z), _png(rgb, w, h))
    if edited is None:
        if z == zdata:
            return None
        # A different compressed-plane length may change zero padding.
        tables, codes = _shell(w, padded, q)[1]
        src = jpeg._Reader(color, tables)
        sink = jpeg._Writer(codes)
        for _ in range(w * padded // 256):
            for channel in (1, 1, 0, 0, 0, 0):
                sink.block(channel, *src.block(channel))
        bits = src.limit - src.pos
        _check(0 <= bits < 32 and int.from_bytes(color[-4:], 'big') & ((1 << bits) - 1) == 0)
        edited = _finish(sink, len(z))
    header = struct.pack('<4sIIhhHHI', b'FRAM', 16+len(z)+len(edited), frame, 0, 0, w, padded, len(z))
    return header + z + edited


def rebuild(raw, member, replacements):
    """Mapping from zero-based frame number to (opaque color PNG, gray PNG), either optional."""
    _check(type(replacements) is dict)
    return rebuild_stream(raw, member, tuple(replacements), replacements.__getitem__)


def rebuild_stream(raw, member, frames, load):
    """Fetch one PNG pair at a time, keeping input memory independent of frame count."""
    expected = _source(raw, member)
    spans = _layout(raw, expected, None)
    _check(type(frames) is tuple and len(frames) <= len(spans)
           and all(type(k) is int and 0 <= k < len(spans) for k in frames)
           and len(frames) == len(set(frames)))
    out = bytearray(raw[:168])
    for frame, (start, stop) in enumerate(spans):
        packet = None
        if frame in frames:
            pair = load(frame)
            try:
                packet = _change(raw, expected, frame, pair)
            except (OSError, ValueError, IndexError, struct.error, Image.DecompressionBombError):
                raise GameAssetError('image', 'Cannot encode this AJPM frame') from None
            del pair
        out.extend(packet or raw[start:stop])
        _check(len(out) <= 32 * 1024**2)
    struct.pack_into('<I', out, 4, len(out))
    return bytes(out)


def verify_edit(old, raw):
    """Check all framing, keep unknown header bytes and validate each modified packet."""
    _check(type(old) is bytes)
    digest = sha256(old).hexdigest()
    member = next((k for k, v in STOCK.items() if v.digest == digest), None)
    expected = _source(old, member)
    before, after = (_layout(data, expected, None) for data in (old, raw))
    _check(raw[:4] == old[:4] and raw[8:168] == old[8:168])
    changed = []
    for frame, ((a, b), (c, d)) in enumerate(zip(before, after, strict=True)):
        if old[a:b] == raw[c:d]:
            continue
        w, h, padded, (zdata, color) = _layout(raw, expected, frame)
        plane = _plane(zdata, w * padded)
        _check(not any(plane[w*h:]))
        _to_jpeg(color, w, padded, raw[40:168])
        changed.append(frame)
    return tuple(changed)


def read_back(old, raw, member, frame):
    expected = _source(old, member)
    _check(type(frame) is int and 0 <= frame < expected.count)
    verify_edit(old, raw)
    w, h, padded, (zdata, color) = _layout(raw, expected, frame)
    return _views(raw, w, h, padded, zdata, color)
