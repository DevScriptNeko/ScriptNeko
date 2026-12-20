# SPDX-License-Identifier: GPL-3.0-only
"""Independent PNG3 animation transport: native patch rectangles, never composites.

Format reference: https://www.w3.org/TR/2025/REC-png-3-20250624/ section 11.3.6.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from struct import pack, unpack
from zlib import crc32

from scriptneko.sdk import (GameAssetError, ImageDocument, ImageFrame,
                            decode_png_rgba, encode_rgba_png)
from .archive import same

VARIANT = "apng8-rgba-native-rectangles-v1"
SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_BYTES = 32 * 1024**2
MAX_PIXELS = 128000000
MAX_FRAMES = 128


def fail(message, code="image"):
    raise GameAssetError(code, message)


def chunk(kind, data):
    return pack(">I", len(data)) + kind + data + pack(">I", crc32(kind + data))


@dataclass(frozen=True)
class Rectangle:
    width: int
    height: int
    x: int
    y: int
    delay_numerator: int
    delay_denominator: int
    dispose: int
    blend: int
    poster: bool = False


@dataclass(frozen=True)
class Layout:
    header: bytes
    plays: int
    chunks: tuple
    rectangles: tuple
    data_indices: tuple


def parse(raw):
    if type(raw) is not bytes or not 33 <= len(raw) <= MAX_BYTES or raw[:8] != SIGNATURE:
        fail("Expected a bounded PNG animation", "limit")
    at, chunks, sequence = 8, [], 0
    header = animation = None
    rects, sources = [], []
    active = None
    idat_seen = idat_closed = ended = False
    pixels = 0
    # Ancillary metadata with dependencies on compressed image data is refused.
    known = {b"tEXt", b"zTXt", b"iTXt", b"gAMA", b"sRGB", b"cHRM",
             b"pHYs", b"sBIT", b"bKGD", b"tIME", b"iCCP", b"eXIf"}
    while at < len(raw):
        if len(chunks) >= 100000 or at + 12 > len(raw):
            fail("Truncated PNG chunk or excessive chunk count", "limit")
        size = unpack(">I", raw[at:at + 4])[0]
        stop = at + 12 + size
        if stop > len(raw):
            fail("PNG chunk exceeds its source")
        kind, data = raw[at + 4:at + 8], raw[at + 8:at + 8 + size]
        if (any(not (65 <= c <= 90 or 97 <= c <= 122) for c in kind)
                or kind[2] & 32 or crc32(kind + data) != unpack(">I", raw[stop - 4:stop])[0]):
            fail("Invalid PNG chunk type or CRC")
        index = len(chunks)
        chunks.append((kind, data))
        at = stop
        if index == 0 and kind != b"IHDR":
            fail("PNG must start with IHDR")
        if kind == b"IHDR":
            if header is not None or len(data) != 13:
                fail("Duplicate or invalid PNG header")
            w, h, depth, color, compression, filtering, interlace = unpack(">IIBBBBB", data)
            if not (1 <= w <= 8192 and 1 <= h <= 8192) or (depth, color, compression, filtering, interlace) != (8, 6, 0, 0, 0):
                fail("Only bounded noninterlaced native RGBA8 animations are admitted")
            header = data
        elif kind == b"acTL":
            if animation is not None or idat_seen or len(data) != 8:
                fail("Invalid animation control ordering")
            animation = unpack(">II", data)
            if not 1 <= animation[0] <= MAX_FRAMES:
                fail("Animation frame budget exceeded", "limit")
        elif kind == b"fcTL":
            if animation is None or len(data) != 26 or (active is not None and not sources[active]):
                fail("Missing animation control or frame pixels")
            seq, fw, fh, x, y, num, den, dispose, blend = unpack(">IIIIIHHBB", data)
            if seq != sequence:
                fail("Animation sequence counter is not contiguous")
            sequence += 1
            if not (1 <= fw <= 8192 and 1 <= fh <= 8192 and x + fw <= w and y + fh <= h and dispose <= 2 and blend <= 1):
                fail("Invalid native animation rectangle or control")
            if not idat_seen and (fw, fh, x, y) != (w, h, 0, 0):
                fail("Default animation frame must match the PNG canvas")
            active = len(rects)
            rects.append(Rectangle(fw, fh, x, y, num, den, dispose, blend))
            sources.append([])
            pixels += fw * fh
        elif kind == b"IDAT":
            if animation is None or idat_closed:
                fail("Invalid default image stream ordering")
            if not idat_seen:
                if active is None:
                    active = len(rects)
                    rects.append(Rectangle(w, h, 0, 0, 0, 0, 0, 0, True))
                    sources.append([])
                    pixels += w * h
                idat_seen = True
            sources[active].append(index)
        elif kind == b"fdAT":
            if not idat_seen or active is None or len(data) < 5 or rects[active].poster or (sources[active] and chunks[sources[active][0]][0] == b"IDAT"):
                fail("Invalid animation data stream ordering")
            if unpack(">I", data[:4])[0] != sequence:
                fail("Animation sequence counter is not contiguous")
            sequence += 1
            sources[active].append(index)
        elif kind == b"IEND":
            if data or at != len(raw):
                fail("PNG animation must end exactly at IEND")
            ended = True
        elif kind not in known:
            if not kind[0] & 32 or not kind[3] & 32 or kind in (b"dSIG", b"hIST"):
                fail("Unqualified critical or unsafe-to-copy PNG metadata")
        if idat_seen and kind != b"IDAT":
            idat_closed = True
        if pixels > MAX_PIXELS or len(rects) > MAX_FRAMES:
            fail("Native animation patch budget exceeded", "limit")
    if not ended or animation is None or not idat_seen or any(not s for s in sources) or sum(not r.poster for r in rects) != animation[0]:
        fail("Incomplete PNG animation or frame count mismatch")
    return Layout(header, animation[1], tuple(chunks), tuple(rects), tuple(tuple(s) for s in sources))


def frame_png(layout, ordinal):
    rect = layout.rectangles[ordinal]
    data = [SIGNATURE, chunk(b"IHDR", pack(">II", rect.width, rect.height) + layout.header[8:])]
    for index in layout.data_indices[ordinal]:
        kind, payload = layout.chunks[index]
        data.append(chunk(b"IDAT", payload[4:] if kind == b"fdAT" else payload))
    data.append(chunk(b"IEND", b""))
    return b"".join(data)


class NativeApngImage:
    api_version, version, can_write, parallel_decode = 1, "1.0.0", True, True
    codec_id = "vn_tyrano_electron:apng"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            fail("Select native RGBA8 APNG patch rectangles", "config")

    def decode(self, raw, config):
        self.validate_config(config)
        layout = parse(raw)
        frames = []
        for i, rect in enumerate(layout.rectangles):
            png = frame_png(layout, i)
            decode_png_rgba(png)
            frames.append(ImageFrame(f"patch-{i:03d}", png, rect.width, rect.height, rect))
        return ImageDocument(self.codec_id, raw, tuple(frames), layout)

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or type(document.raw) is not bytes:
            fail("Expected the original native APNG document", "snapshot")
        original = document.raw
        baseline = self.decode(original, {"variant": VARIANT})
        if not same(document, baseline):
            fail("Native APNG document was modified", "snapshot")
        self.validate_config(config)
        if not isinstance(replacements, Mapping):
            fail("Expected bounded native patch replacements", "mapping")
        targets = {}
        total = 0
        for key, value in replacements.items():
            if type(key) is not str or type(value) is not bytes or key in targets or len(targets) >= MAX_FRAMES:
                fail("Invalid native patch replacement", "mapping")
            total += len(value)
            if total > MAX_BYTES * 4:
                fail("Replacement byte budget exceeded", "limit")
            targets[key] = value
        if not same(document, baseline):
            fail("Native APNG document changed during callbacks", "snapshot")
        frames = {f.frame_id: (i, f) for i, f in enumerate(baseline.frames)}
        if set(targets) - set(frames):
            fail("Unknown native animation patch", "mapping")
        edits = {}
        expected = {}
        for key, value in targets.items():
            i, frame = frames[key]
            w, h, rgba = decode_png_rgba(value)
            if (w, h) != (frame.width, frame.height):
                fail("Native animation patch dimensions must remain unchanged")
            expected[i] = rgba
            if rgba == decode_png_rgba(frame.png)[2]:
                continue
            normalized = encode_rgba_png(w, h, rgba)
            pos, streams = 8, []
            while pos < len(normalized):
                n = unpack(">I", normalized[pos:pos + 4])[0]
                if normalized[pos + 4:pos + 8] == b"IDAT":
                    streams.append(normalized[pos + 8:pos + 8 + n])
                pos += 12 + n
            edits[i] = b"".join(streams)
        if not edits:
            if not same(document, baseline):
                fail("Native APNG document changed during callbacks", "snapshot")
            return original
        layout = baseline.state
        owner = {index: i for i, indices in enumerate(layout.data_indices) for index in indices}
        output, sequence = [SIGNATURE], 0
        for index, (kind, data) in enumerate(layout.chunks):
            i = owner.get(index)
            if i in edits:
                if index != layout.data_indices[i][0]:
                    continue
                data = (bytes(4) if kind == b"fdAT" else b"") + edits[i]
            if kind in (b"fcTL", b"fdAT"):
                data = pack(">I", sequence) + data[4:]
                sequence += 1
            output.append(chunk(kind, data))
        result = b"".join(output)
        after = self.decode(result, {"variant": VARIANT})
        if after.state.header != layout.header or after.state.plays != layout.plays or after.state.rectangles != layout.rectangles:
            fail("Native animation controls changed")
        for i, (before, frame) in enumerate(zip(baseline.frames, after.frames, strict=True)):
            if i not in edits and before.png != frame.png:
                fail("An unselected native patch stream changed")
            if i in expected and decode_png_rgba(frame.png)[2] != expected[i]:
                fail("A selected native patch did not retain its exact pixels")
        if not same(document, baseline):
            fail("Native APNG document changed during callbacks", "snapshot")
        return result
