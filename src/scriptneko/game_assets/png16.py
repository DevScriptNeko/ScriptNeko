"""Lossless native RGB/RGBA16 storage with explicit RGBA8 editing views.

PNG network-order samples and byte filters follow W3C PNG Third Edition,
sections 7/9/11: https://www.w3.org/TR/png-3/. This independent implementation
uses stdlib only; it does not copy libpng code or invoke game libraries.

Views use the most significant byte. Editing a channel maps its new byte v to
v*257; every unchanged native 16-bit channel retains both original bytes.
"""

from dataclasses import dataclass
import struct
import zlib

from .contracts import GameAssetError

SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _error(message, code="image"):
    raise GameAssetError(code, message)


def _budget(width, height, channels, maximum):
    expected = (width * channels * 2 + 1) * height
    if expected > maximum:
        _error("Native PNG16 exceeds its expanded scanline byte budget", "limit")
    return expected


@dataclass(frozen=True)
class Pixels16:
    samples: bytes
    rgba: bytes
    transparent: bytes | None


def decode(width, height, color, chunks, *, maximum):
    """Decode already CRC/header-validated noninterlaced RGB/RGBA16 chunks."""
    channels = 3 if color == 2 else 4
    expected = _budget(width, height, channels, maximum)
    transparency = None
    seen_idat = False
    compressed = []
    for kind, payload, _encoded in chunks:
        if kind == b"tRNS":
            if color != 2 or transparency is not None or len(payload) != 6 or seen_idat:
                _error("RGB16 tRNS must be one six-byte key before image data")
            transparency = payload
        if kind == b"IDAT":
            seen_idat = True
            compressed.append(payload)
    try:
        decoder = zlib.decompressobj()
        scanlines = decoder.decompress(b"".join(compressed), expected + 1)
    except zlib.error as error:
        raise GameAssetError(
            "image", "Native PNG16 has invalid image compression"
        ) from error
    if len(scanlines) > expected or decoder.unconsumed_tail:
        _error("Native PNG16 expands beyond its declared scanline budget", "limit")
    if len(scanlines) != expected or not decoder.eof or decoder.unused_data:
        _error("Native PNG16 scanlines are truncated or contain trailing streams")
    stride, bpp = width * channels * 2, channels * 2
    samples = bytearray()
    previous = bytearray(stride)
    for y in range(height):
        at = y * (stride + 1)
        filtering = scanlines[at]
        row = bytearray(scanlines[at + 1 : at + stride + 1])
        if filtering > 4:
            _error("Native PNG16 has an unknown scanline filter")
        if filtering == 1:
            for x in range(bpp, stride):
                row[x] = (row[x] + row[x - bpp]) & 255
        elif filtering == 2:
            for x in range(stride):
                row[x] = (row[x] + previous[x]) & 255
        elif filtering == 3:
            for x in range(stride):
                left = row[x - bpp] if x >= bpp else 0
                row[x] = (row[x] + ((left + previous[x]) // 2)) & 255
        elif filtering == 4:
            for x in range(stride):
                left = row[x - bpp] if x >= bpp else 0
                above = previous[x]
                corner = previous[x - bpp] if x >= bpp else 0
                prediction = left + above - corner
                a, b, c = (
                    abs(prediction - left),
                    abs(prediction - above),
                    abs(prediction - corner),
                )
                predictor = left if a <= b and a <= c else above if b <= c else corner
                row[x] = (row[x] + predictor) & 255
        samples.extend(row)
        previous = row
    del scanlines
    count = width * height
    rgba = bytearray(count * 4)
    for channel in range(channels):
        rgba[channel::4] = samples[channel * 2 :: bpp]
    if channels == 3:
        rgba[3::4] = b"\xff" * count
        if transparency is not None:
            for i in range(count):
                if samples[i * 6 : i * 6 + 6] == transparency:
                    rgba[i * 4 + 3] = 0
    return Pixels16(bytes(samples), bytes(rgba), transparency)


def _chunk(kind, payload):
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
    )


def rebuild(width, height, color, chunks, pixels, *, maximum, output_limit):
    """Return native PNG16 pixels, or None when all RGBA8 channels are unchanged.

    RGB16 remains RGB16 while its exact tRNS key can represent the requested
    alpha. Otherwise promote to RGBA16, retaining original RGB sample bits.
    """
    if type(pixels) is not bytes or len(pixels) != width * height * 4:
        _error("PNG16 replacement pixels do not match their native canvas", "contract")
    native = decode(width, height, color, chunks, maximum=maximum)
    if pixels == native.rgba:
        return None
    channels = 3 if color == 2 else 4
    stride = channels * 2
    samples = bytearray(native.samples)
    count = width * height
    for channel in range(channels):
        before, after = native.rgba[channel::4], pixels[channel::4]
        for i, (old, new) in enumerate(zip(before, after)):
            if old != new:
                at = i * stride + channel * 2
                samples[at] = samples[at + 1] = new
    transparency = native.transparent
    if channels == 3:
        promote = False
        for i in range(count):
            implicit_alpha = (
                0
                if transparency is not None
                and samples[i * 6 : i * 6 + 6] == transparency
                else 255
            )
            if pixels[i * 4 + 3] != implicit_alpha:
                promote = True
                break
        if promote:
            _budget(width, height, 4, maximum)
            promoted = bytearray(count * 8)
            for component in range(6):
                promoted[component::8] = samples[component::6]
            promoted[6::8] = promoted[7::8] = pixels[3::4]
            samples = promoted
            channels, color, transparency = 4, 6, None
    _budget(width, height, channels, maximum)
    parts = [
        SIGNATURE,
        _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 16, color, 0, 0, 0)),
    ]
    if transparency is not None:
        parts.append(_chunk(b"tRNS", transparency))
    used = sum(map(len, parts)) + 12  # Reserve IEND before image compression.

    def append(payload):
        nonlocal used
        for at in range(0, len(payload), 65536):
            chunk = _chunk(b"IDAT", payload[at : at + 65536])
            used += len(chunk)
            if used > output_limit:
                _error("Encoded PNG16 exceeds its native output byte budget", "limit")
            parts.append(chunk)

    compressor = zlib.compressobj(1)
    row_bytes = width * channels * 2
    for y in range(height):
        append(compressor.compress(b"\0"))
        append(compressor.compress(samples[y * row_bytes : (y + 1) * row_bytes]))
    append(compressor.flush())
    parts.append(_chunk(b"IEND", b""))
    return b"".join(parts)
