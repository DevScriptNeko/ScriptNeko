# SPDX-License-Identifier: GPL-3.0-only
"""Bounded native GIF displayed frames -> qualified Chromium PNG/APNG bodies.

Independent GIF89a record/LZW/composition implementation. Pillow supplies a
second decode oracle; no game, renderer or JavaScript is executed.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from struct import pack, unpack_from
from types import MappingProxyType
from zlib import compress, crc32

from PIL import Image
from scriptneko.sdk import (
    GameAssetError,
    ImageDocument,
    ImageFrame,
    decode_png_rgba,
    encode_rgba_png,
)
from .apng import NativeApngImage, parse as parse_apng, chunk, SIGNATURE
from .archive import same
from .loader_package import capture

VARIANT = "electron-7.1.2-chromium-78-gif-png-display-v1"
CONFIG = {"variant": VARIANT}
MAX_SOURCE = 1024**2
MAX_BYTES = 8 * 1024**2
MAX_PIXELS = 8 * 1024**2
MAX_FRAMES = 128


def fail(message, code="image"):
    raise GameAssetError(code, message)


def lzw(data, minimum, size):
    if not 2 <= minimum <= 8 or not data or not 0 < size <= MAX_PIXELS:
        fail("GIF LZW parameters exceed the qualified bounds")
    clear, position, previous = 1 << minimum, 0, None
    initial = tuple(bytes((n,)) for n in range(clear)) + (None, None)
    width, table = minimum + 1, list(initial)
    output, first = bytearray(), True
    while position + width <= len(data) * 8:
        at, shift = divmod(position, 8)
        code = (int.from_bytes(data[at : at + 3], "little") >> shift) & (
            (1 << width) - 1
        )
        position += width
        if first and code != clear:
            fail("GIF LZW stream requires its initial clear code")
        first = False
        if code == clear:
            width, table, previous = minimum + 1, list(initial), None
            continue
        if code == clear + 1:
            if len(output) != size or len(data) * 8 - position >= 8:
                fail("GIF LZW end or decoded length is inconsistent")
            return bytes(output)
        if code < len(table) and table[code] is not None:
            value = table[code]
        elif code == len(table) and previous is not None:
            value = previous + previous[:1]
        else:
            fail("GIF LZW dictionary reference is invalid")
        if len(output) + len(value) > size:
            fail("GIF LZW output exceeds its exact pixel count", "limit")
        output.extend(value)
        if previous is not None and len(table) < 4096:
            table.append(previous + value[:1])
            if len(table) == 1 << width and width < 12:
                width += 1
        previous = value
    fail("GIF LZW stream is truncated")


@dataclass(frozen=True)
class Gif:
    width: int
    height: int
    delays: tuple
    plays: int
    frames: tuple


def canonical_alpha(pixels):
    result = bytearray(pixels)
    for at in range(0, len(result), 4):
        if result[at + 3] == 0:
            result[at : at + 3] = b"\0\0\0"
    return bytes(result)


def gif(raw):
    if (
        type(raw) is not bytes
        or not 14 <= len(raw) <= MAX_SOURCE
        or raw[:6] not in (b"GIF87a", b"GIF89a")
    ):
        fail("Expected a bounded qualified GIF87a/89a source")
    width, height, flags, background, aspect = unpack_from("<HHBBB", raw, 6)
    if (
        not 0 < width <= 4096
        or not 0 < height <= 4096
        or width * height > MAX_PIXELS
        or aspect
    ):
        fail("GIF canvas or pixel aspect needs separate qualification", "limit")
    at = 13

    def take(count):
        nonlocal at
        if count < 0 or at + count > len(raw):
            fail("GIF record is truncated")
        value = raw[at : at + count]
        at += count
        return value

    def blocks():
        result = bytearray()
        while True:
            size = take(1)[0]
            if not size:
                return bytes(result)
            result.extend(take(size))

    global_palette = take(3 * (1 << ((flags & 7) + 1))) if flags & 128 else b""
    if global_palette and background >= len(global_palette) // 3:
        fail("GIF background index is outside its palette")
    canvas = bytearray(width * height * 4)
    frames, delays, gce, loop, ended = [], [], None, None, False
    while at < len(raw):
        kind = take(1)[0]
        if kind == 0x3B:
            ended = True
            break
        if kind == 0x21:
            extension = take(1)[0]
            if extension == 0xF9:
                if gce is not None or take(1) != b"\4":
                    fail("GIF graphic control must be unique before each image")
                packed, delay, transparent = unpack_from("<BHB", take(4))
                if take(1) != b"\0" or packed & 0xE2 or ((packed >> 2) & 7) > 3:
                    fail(
                        "GIF user-input, reserved or unknown disposal controls are unsupported"
                    )
                gce = ((packed >> 2) & 7, delay, transparent if packed & 1 else None)
            elif extension == 0xFF:
                if take(1) != b"\13":
                    fail(
                        "Unknown GIF application metadata requires separate qualification"
                    )
                identifier = take(11)
                payload = blocks()
                if identifier == b"XMP DataXMP":
                    # Matching native Skia skips non-loop application records.
                    # The complete original XMP bytes remain in the envelope.
                    continue
                if identifier != b"NETSCAPE2.0" or loop is not None:
                    fail(
                        "Unknown GIF application metadata requires separate qualification"
                    )
                if len(payload) != 3 or payload[0] != 1:
                    fail("Invalid GIF animation loop control")
                loop = unpack_from("<H", payload, 1)[0]
            elif extension == 0xFE:
                blocks()  # Inert comments remain preserved in the original envelope.
            else:
                fail("GIF plain-text or unknown extensions are not silently dropped")
            continue
        if kind != 0x2C or len(frames) >= MAX_FRAMES:
            fail("GIF image sequence exceeds its supported record grammar", "limit")
        left, top, fw, fh, packed = unpack_from("<HHHHB", take(9))
        if (
            not fw
            or not fh
            or left + fw > width
            or top + fh > height
            or packed & 0x18
            or (len(frames) + 1) * width * height > MAX_PIXELS
        ):
            fail(
                "GIF image descriptor exceeds its exact canvas or aggregate budget",
                "limit",
            )
        palette = (
            take(3 * (1 << ((packed & 7) + 1))) if packed & 128 else global_palette
        )
        if not palette:
            fail("GIF image requires an explicit color table")
        minimum = take(1)[0]
        indexes = lzw(blocks(), minimum, fw * fh)
        if packed & 64:
            ordered = bytearray(len(indexes))
            offset = 0
            for first, step in ((0, 8), (4, 8), (2, 4), (1, 2)):
                for row in range(first, fh, step):
                    ordered[row * fw : (row + 1) * fw] = indexes[offset : offset + fw]
                    offset += fw
            indexes = bytes(ordered)
        disposal, delay, transparent = gce or (0, 0, None)
        gce = None
        if transparent is not None and transparent >= len(palette) // 3:
            fail("GIF transparent index is outside the active palette")
        if disposal == 2 and transparent is None:
            fail("Opaque GIF restore-background semantics need separate qualification")
        previous = bytes(canvas)
        for y in range(fh):
            for x in range(fw):
                index = indexes[y * fw + x]
                if index >= len(palette) // 3:
                    fail("GIF pixel references an unavailable palette entry")
                if index != transparent:
                    pos = ((top + y) * width + left + x) * 4
                    canvas[pos : pos + 4] = palette[index * 3 : index * 3 + 3] + b"\xff"
        frames.append(bytes(canvas))
        delays.append(delay)
        if disposal == 2:
            for row in range(top, top + fh):
                canvas[(row * width + left) * 4 : (row * width + left + fw) * 4] = (
                    b"\0" * (fw * 4)
                )
        elif disposal == 3:
            canvas[:] = previous
    if not ended or at != len(raw) or gce is not None or not frames:
        fail("GIF trailer or control scope is inconsistent")
    if len(frames) > 1 and (loop != 0 or any(delay < 2 for delay in delays)):
        fail("Only infinite GIF animations with delays at least 20 ms are qualified")
    if (
        len(frames) > 1
        and any(canvas)
        and any(alpha != 255 for alpha in frames[0][3::4])
    ):
        fail(
            "GIF loop restart may retain visible prior-cycle pixels; separate qualification required"
        )
    # A distinct decoder and compositor must agree on all displayed RGBA views.
    try:
        with Image.open(BytesIO(raw)) as image:
            if (
                image.format != "GIF"
                or image.size != (width, height)
                or image.n_frames != len(frames)
            ):
                fail("Independent GIF metadata decode disagrees")
            for number, pixels in enumerate(frames):
                image.seek(number)
                with image.convert("RGBA") as rgba:
                    if canonical_alpha(rgba.tobytes()) != pixels:
                        fail("Independent GIF displayed-frame decode disagrees")
                if image.info.get("duration", 0) != delays[number] * 10:
                    fail("Independent GIF frame timing disagrees")
    except (OSError, ValueError, EOFError) as error:
        raise GameAssetError("image", "Independent GIF decode failed") from error
    return Gif(width, height, tuple(delays), 0 if len(frames) > 1 else 1, tuple(frames))


def png_chunks(raw):
    if (
        type(raw) is not bytes
        or not 1 <= len(raw) <= MAX_BYTES
        or not raw.startswith(SIGNATURE)
    ):
        fail("Expected the bounded promoted PNG body")
    at, result = 8, []
    allowed = {b"IHDR", b"snGm", b"acTL", b"fcTL", b"IDAT", b"fdAT", b"IEND"}
    while at + 12 <= len(raw):
        size = unpack_from(">I", raw, at)[0]
        if size > MAX_BYTES or at + size + 12 > len(raw):
            fail("Promoted PNG chunk exceeds its byte bounds")
        kind, data = raw[at + 4 : at + 8], raw[at + 8 : at + 8 + size]
        if (
            kind not in allowed
            or crc32(kind + data) != unpack_from(">I", raw, at + 8 + size)[0]
        ):
            fail("Promoted PNG metadata is unknown or CRC-invalid")
        result.append((kind, data))
        at += size + 12
        if kind == b"IEND":
            break
    if (
        at != len(raw)
        or not result
        or result[0][0] != b"IHDR"
        or result[-1] != (b"IEND", b"")
    ):
        fail("Promoted PNG framing is invalid")
    originals = [
        data[4:]
        for kind, data in result
        if kind == b"snGm" and data.startswith(b"SNG1")
    ]
    if len(originals) != 1 or sum(kind == b"snGm" for kind, _ in result) != 1:
        fail("Promoted PNG requires its unique original GIF envelope")
    return tuple(result), originals[0]


def read(raw):
    if type(raw) is bytes and raw.startswith((b"GIF87a", b"GIF89a")):
        native = gif(raw)
        return raw, native
    chunks, original = png_chunks(raw)
    native = gif(original)
    header = pack(">IIBBBBB", native.width, native.height, 8, 6, 0, 0, 0)
    if chunks[0] != (b"IHDR", header):
        fail("Promoted PNG changed its qualified GIF canvas")
    if len(native.frames) == 1:
        if any(kind in (b"acTL", b"fcTL", b"fdAT") for kind, _ in chunks):
            fail("Static GIF promotion cannot acquire animation controls")
        width, height, pixels = decode_png_rgba(raw)
        if (width, height) != (native.width, native.height):
            fail("Static GIF promotion changed its geometry")
        frames = (pixels,)
    else:
        layout = parse_apng(raw)
        if layout.plays != 0 or len(layout.rectangles) != len(native.frames):
            fail("Promoted animation changed its loop or frame count")
        for frame, delay in zip(layout.rectangles, native.delays, strict=True):
            if (
                frame.width,
                frame.height,
                frame.x,
                frame.y,
                frame.dispose,
                frame.blend,
                frame.poster,
            ) != (native.width, native.height, 0, 0, 0, 0, False) or (
                frame.delay_numerator,
                frame.delay_denominator,
            ) != (
                delay,
                100,
            ):
                fail(
                    "Promoted animation changed its displayed-frame timing or source blend"
                )
        decoded = NativeApngImage().decode(
            raw, {"variant": "apng8-rgba-native-rectangles-v1"}
        )
        frames = tuple(decode_png_rgba(frame.png)[2] for frame in decoded.frames)
    return original, Gif(
        native.width, native.height, native.delays, native.plays, frames
    )


def rebuild(original, native, frames):
    result = bytearray(
        SIGNATURE
        + chunk(b"IHDR", pack(">IIBBBBB", native.width, native.height, 8, 6, 0, 0, 0))
    )
    result.extend(chunk(b"snGm", b"SNG1" + original))
    animated, sequence = len(frames) > 1, 0
    if animated:
        result.extend(chunk(b"acTL", pack(">II", len(frames), native.plays)))
    for number, pixels in enumerate(frames):
        if animated:
            result.extend(
                chunk(
                    b"fcTL",
                    pack(
                        ">IIIIIHHBB",
                        sequence,
                        native.width,
                        native.height,
                        0,
                        0,
                        native.delays[number],
                        100,
                        0,
                        0,
                    ),
                )
            )
            sequence += 1
        scan = b"".join(
            b"\0" + pixels[y * native.width * 4 : (y + 1) * native.width * 4]
            for y in range(native.height)
        )
        packed = compress(scan, 6)
        if number == 0:
            result.extend(chunk(b"IDAT", packed))
        else:
            result.extend(chunk(b"fdAT", pack(">I", sequence) + packed))
            sequence += 1
        if len(result) > MAX_BYTES - 12:
            fail("Promoted GIF PNG exceeds its byte budget", "limit")
    result.extend(chunk(b"IEND", b""))
    return bytes(result)


class ChromiumGifPng:
    api_version = 1
    codec_id = "vn_tyrano_electron:chromium-gif-png-lossless"
    version = "1.0.0"
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if (
            not isinstance(config, Mapping)
            or set(config) != {"variant"}
            or type(config.get("variant")) is not str
            or config["variant"] != VARIANT
        ):
            fail(
                "Select the exact qualified Chromium GIF displayed-frame loader",
                "config",
            )

    def decode(self, raw, config):
        self.validate_config(config)
        _, native = read(raw)
        frames = tuple(
            ImageFrame(
                f"display-{n:06d}",
                encode_rgba_png(native.width, native.height, pixels),
                native.width,
                native.height,
                state=MappingProxyType(
                    dict(index=n, delay_cs=native.delays[n], plays=native.plays)
                ),
            )
            for n, pixels in enumerate(native.frames)
        )
        return ImageDocument(self.codec_id, raw, frames)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not ImageDocument or type(document.raw) is not bytes:
            fail("GIF promotion requires its original image snapshot", "snapshot")
        raw = document.raw
        baseline = self.decode(raw, config)
        if not same(document, baseline):
            fail("GIF displayed-frame snapshot changed", "snapshot")
        values = capture(replacements, len(baseline.frames))
        known = {frame.frame_id: n for n, frame in enumerate(baseline.frames)}
        if (
            set(values) - set(known)
            or any(
                type(value) is not bytes or not 1 <= len(value) <= MAX_BYTES
                for value in values.values()
            )
            or sum(len(value) for value in values.values()) > MAX_BYTES
        ):
            fail(
                "GIF replacement references unknown frames or mutable PNG bytes",
                "mapping",
            )
        original, native = read(raw)
        frames = list(native.frames)
        for key, incoming in values.items():
            width, height, pixels = decode_png_rgba(incoming)
            if (width, height) != (native.width, native.height):
                fail("GIF displayed-frame dimensions must remain unchanged")
            frames[known[key]] = pixels
        if not same(document, self.decode(raw, config)):
            fail("GIF snapshot changed during replacement capture", "snapshot")
        if tuple(frames) == native.frames:
            return raw
        result = rebuild(original, native, frames)
        kept, fresh = read(result)
        if kept != original or fresh != Gif(
            native.width, native.height, native.delays, native.plays, tuple(frames)
        ):
            fail("Promoted GIF displayed pixels or controls failed verification")
        if not same(document, self.decode(raw, config)):
            fail("GIF snapshot changed during native verification", "snapshot")
        return result
