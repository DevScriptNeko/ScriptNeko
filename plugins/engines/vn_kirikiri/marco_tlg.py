# SPDX-License-Identifier: GPL-3.0-only
"""Large raw four-channel TLG5 for the reviewed Marco foreground archive."""
from collections.abc import Mapping
from hashlib import sha256
import re
import struct
from threading import local

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from . import tlg5


VARIANT = 'marco-foreground-tlg5-v1'
_MAX_FRAME = 8_300_000
_ZEROES = re.compile(b'\0{8,}')
_recent = local()


def _check(ok):
    if not ok:
        raise GameAssetError('image', 'Invalid Marco foreground image or frame')


def candidate(raw):
    if type(raw) is not bytes or not 28 <= len(raw) <= tlg5.MAX_BYTES or not raw.startswith(tlg5.RAW + b'\x04'):
        return False
    width, height, rows = struct.unpack_from('<III', raw, 12)
    return (rows == 4 and 0 < width <= 5_000 and 0 < height <= 4_096
            and tlg5.MAX_PIXELS < width * height <= 20_000_000)


def _frame_ranges(width, height):
    rows = _MAX_FRAME // width
    for top in range(0, height, rows):
        bottom = min(height, top + rows)
        label = 'image' if height <= rows else f'rows-{top}-{bottom - 1}'
        yield label, top, bottom


def _project(raw, src):
    frames = []
    width = src.width
    for label, top, bottom in _frame_ranges(width, src.height):
        data = src.pixels[top * width * 4:bottom * width * 4]
        png = encode_rgba_png(width, bottom - top, data)
        frames.append(ImageFrame(label, png, width, bottom - top))
    return ImageDocument(tlg5.ID, raw, tuple(frames))


def _fingerprint(doc):
    """Keep only digests and geometry of the last successful projection."""
    _check(type(doc.codec_id) is str and doc.codec_id == tlg5.ID
           and type(doc.api_version) is int and doc.api_version == 1
           and doc.state is None and type(doc.raw) is bytes and type(doc.frames) is tuple)
    parts = []
    for frame in doc.frames:
        _check(type(frame) is ImageFrame and frame.state is None and type(frame.frame_id) is str
               and type(frame.width) is type(frame.height) is int and type(frame.png) is bytes)
        parts.append((frame.frame_id, frame.width, frame.height, sha256(frame.png).digest()))
    return sha256(doc.raw).digest(), tuple(parts)


def decode(raw):
    _recent.projection = None
    doc = _project(raw, tlg5.decode(raw, marco=True))
    _recent.projection = _fingerprint(doc)
    return doc


def _deltas(pixels, width, top, bottom, np):
    stride = width * 4
    if np is not None:
        block = np.frombuffer(pixels, dtype=np.uint8, count=(bottom - top) * stride, offset=top * stride)
        rows = block.reshape(-1, width, 4)
        delta = rows.copy()
        delta[1:] -= rows[:-1]
        if top:
            delta[0] -= np.frombuffer(pixels, dtype=np.uint8, count=stride, offset=(top - 1) * stride).reshape(width, 4)
        delta[:, 1:] -= delta[:, :-1].copy()
        delta[:, :, 0] -= delta[:, :, 1]
        delta[:, :, 2] -= delta[:, :, 1]
        return tuple(delta[:, :, channel].tobytes() for channel in (2, 1, 0, 3))
    channels = [bytearray() for _ in range(4)]
    for y in range(top, bottom):
        left = (0, 0, 0, 0)
        for pos in range(y * stride, (y + 1) * stride, 4):
            value = tuple(pixels[i] - (pixels[i - stride] if y else 0) for i in range(pos, pos + 4))
            r, g, b, a = (x - previous for x, previous in zip(value, left, strict=True))
            for channel, component in zip(channels, (b - g, g, r - g, a), strict=True):
                channel.append(component & 255)
            left = value
    return tuple(bytes(channel) for channel in channels)


def _pack(plane, head):
    # Literal packets plus a single-byte back-reference for long zero runs.
    # This never refers to data before the current plane. Only compressed
    # planes advance the reader's 4096-byte history.
    output = bytearray()
    position = bits = control = 0
    for run in _ZEROES.finditer(plane):
        start, end = run.span()
        stop = start + 1
        while position < stop:
            if bits == 0:
                bulk = (stop - position) // 8
                if bulk:
                    n = 8 * bulk
                    packet = bytearray(9 * bulk)
                    for i in range(8):
                        packet[i + 1::9] = plane[position + i:position + n:8]
                    output.extend(packet)
                    position += n
                    if position == stop:
                        break
                control = len(output)
                output.append(0)
            n = min(stop - position, 8 - bits)
            output.extend(plane[position:position + n])
            position += n
            bits = (bits + n) & 7
        while end - position >= 3:
            if bits == 0:
                control = len(output)
                output.append(0)
            output[control] |= 1 << bits
            n = min(end - position, 273)
            index = (head + position - 1) & 4095
            output.extend((index & 255, (index >> 8) | (min(n - 3, 15) << 4)))
            if n >= 18:
                output.append(n - 18)
            position += n
            bits = (bits + 1) & 7
    if not position or len(output) + len(plane) - position >= len(plane):
        return 1, plane, head
    if bits:
        n = min(len(plane) - position, 8 - bits)
        output.extend(plane[position:position + n])
        position += n
    if position < len(plane):
        n = len(plane) - position
        packet = bytearray(n + (n + 7) // 8)
        for i in range(8):
            packet[i + 1::9] = plane[position + i::8]
        output.extend(packet)
    if len(output) >= len(plane):
        return 1, plane, head
    return 0, bytes(output), (head + len(plane)) & 4095


def _assemble(width, height, pixels):
    header = tlg5.RAW + b'\x04' + struct.pack('<III', width, height, 4)
    result = bytearray(header + bytes(4 * ((height + 3) // 4)))
    head = 0
    np = tlg5._array_backend()
    for top in range(0, height, 4):
        before = len(result)
        for plane in _deltas(pixels, width, top, min(top + 4, height), np):
            mode, data, head = _pack(plane, head)
            result.extend(struct.pack('<BI', mode, len(data)))
            result.extend(data)
        struct.pack_into('<I', result, len(header) + top, len(result) - before)
        if len(result) > tlg5.MAX_BYTES:
            raise GameAssetError('limit', 'Edited Marco TLG5 exceeds 32 MiB')
    return bytes(result)


def _write(src, pixels):
    rebuilt = _assemble(src.width, src.height, pixels)
    fresh = tlg5.decode(rebuilt, marco=True)
    _check((fresh.width, fresh.height, fresh.pixels) == (src.width, src.height, pixels))
    return rebuilt


def encode(document, replacements):
    _check(type(document) is ImageDocument and isinstance(replacements, Mapping))
    # A full scan immediately exports each freshly decoded image unchanged.
    # Reuse proof exactly once, only on this thread, and only for a plain
    # empty dict. Never rely on document identity or keep raw artwork alive.
    proof = getattr(_recent, 'projection', None)
    _recent.projection = None
    if (proof is not None and type(replacements) is dict and not replacements
            and candidate(document.raw) and proof == _fingerprint(document)):
        return document.raw
    raw = document.raw
    source = tlg5.decode(raw, marco=True)
    expected = _project(raw, source)
    _check(document == expected and document.state is None and all(f.state is None for f in document.frames))
    ranges = {key: (top, bottom) for key, top, bottom in _frame_ranges(source.width, source.height)}
    captured = {}
    for key in replacements:
        _check(type(key) is str and key in ranges and key not in captured)
        value = replacements[key]
        _check(type(value) is bytes and len(value) <= tlg5.MAX_BYTES)
        captured[key] = value
    _check(document == expected and document.state is None and all(f.state is None for f in document.frames))
    if not captured:
        return raw
    pixels = bytearray(source.pixels)
    for key, value in captured.items():
        top, bottom = ranges[key]
        width, height, data = decode_png_rgba(value)
        _check((width, height) == (source.width, bottom - top))
        pixels[4 * width * top:4 * width * bottom] = data
    return raw if pixels == source.pixels else _write(source, bytes(pixels))


def verify_edit(old, raw):
    _check(candidate(old) and candidate(raw))
    _check(old[:24] == raw[:24])
    if old == raw:
        tlg5.decode(old, marco=True)
        return
    before = tlg5.decode(old, marco=True)
    after = tlg5.decode(raw, marco=True)
    _check(before.pixels != after.pixels and _assemble(before.width, before.height, after.pixels) == raw)
