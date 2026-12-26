"""Bounded native PNG/JPEG/WebP/BMP and stable spatial image views.

The helper never reads paths, resizes artwork or substitutes a different native
container. PNG metadata follows its safe-copy semantics; JPEG edits must be
exactly representable. Edited WebP uses lossless VP8L with exact transparent
RGB. Engine-specific image formats live in plugins.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
import struct
from types import MappingProxyType
import zlib

from PIL import Image, UnidentifiedImageError, features

from . import png16

from .contracts import (GameAssetError, ImageDocument, ImageFrame, asset_identity, asset_version,
                        MAX_IMAGE_BYTES, MAX_IMAGE_PIXELS)

MAX_BYTES = MAX_IMAGE_BYTES
MAX_PIXELS = MAX_IMAGE_PIXELS


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MAX_PNG_BYTES = 32 * 1024 * 1024
# Some native atlases split IDAT into 8 KiB chunks. A 64 MiB source can
# legitimately exceed 4096 chunks; retain a separate bounded table budget.
MAX_PNG_CHUNKS = 16_384
MAX_ATLAS_PIXELS = 64_000_000
MAX_ATLAS_FRAMES = 4096
MAX_VIEW_BYTES = 256 * 1024 * 1024
TILE_EDGE = 2048
# RGBA8 PNG with uncompressible pixels, scanline filters and zlib overhead
# remains below the 32 MiB host frame limit. This also includes UHD 3840x2160.
MAX_SINGLE_VIEW_PIXELS = 8_300_000
_PNG_UP_MIN_PIXELS = 256 * 256
_PNG_UP_BLOCK_BYTES = 1024 * 1024
MAX_COMPRESSED_METADATA_BYTES = 1024 * 1024
MAX_METADATA_BYTES = 64 * 1024 * 1024
_DECODER_ERRORS = (UnidentifiedImageError, OSError, ValueError, IndexError,
                   SyntaxError, struct.error, zlib.error, Image.DecompressionBombError)


def _error(message, code="image"):
    raise GameAssetError(code, message)


def _size(width, height):
    if not (type(width) is int and type(height) is int and 1 <= width <= 8192
            and 1 <= height <= 8192 and width * height <= MAX_PIXELS):
        _error("Raster image dimensions exceed the pixel budget", "limit")


def _atlas_layout(width, height):
    if not (type(width) is int and type(height) is int and width > 0 and height > 0
            and width * height <= MAX_ATLAS_PIXELS):
        _error("Native atlas exceeds the 64 million pixel budget", "limit")
    if width <= 8192 and height <= 8192 and width * height <= MAX_SINGLE_VIEW_PIXELS:
        return (("0", 0, 0, width, height),)
    columns = (width + TILE_EDGE - 1) // TILE_EDGE
    rows = (height + TILE_EDGE - 1) // TILE_EDGE
    if columns * rows > MAX_ATLAS_FRAMES:
        _error("Native atlas exceeds the host frame-count budget", "limit")
    return tuple((f"tile-{row}-{column}", column * TILE_EDGE, row * TILE_EDGE,
                  min(TILE_EDGE, width - column * TILE_EDGE),
                  min(TILE_EDGE, height - row * TILE_EDGE))
                 for row in range(rows) for column in range(columns))


def _native_size(width, height, atlas=False):
    if type(atlas) is not bool:
        _error("Raster atlas admission must be an explicit boolean", "config")
    if atlas:
        _atlas_layout(width, height)
    else:
        _size(width, height)


class _BudgetBuffer(BytesIO):
    """Pillow must fail before allocating a native output beyond its budget."""
    def __init__(self, limit):
        super().__init__()
        self.limit = limit

    def write(self, value):
        if self.tell() + len(value) > self.limit:
            _error("Encoded image exceeds its output byte budget", "limit")
        return super().write(value)


def _compressed_metadata_size(raw):
    try:
        decoder = zlib.decompressobj()
        decoded = decoder.decompress(raw, MAX_COMPRESSED_METADATA_BYTES + 1)
    except zlib.error as error:
        raise GameAssetError("image", "PNG compressed metadata has an invalid zlib stream") from error
    if (len(decoded) > MAX_COMPRESSED_METADATA_BYTES or decoder.unconsumed_tail
            or not decoder.eof or decoder.unused_data):
        _error("PNG compressed metadata exceeds its budget or stream bounds", "limit")
    return len(decoded)


def _png_chunks(raw, *, atlas=False):
    limit = MAX_BYTES if atlas else MAX_PNG_BYTES
    if type(raw) is not bytes or not 33 <= len(raw) <= limit or raw[:8] != PNG_SIGNATURE:
        _error("A bounded PNG frame is required")
    chunks = []
    position = 8
    metadata_bytes = 0
    seen_idat = ended_idat = seen_palette = False
    while position < len(raw):
        if len(chunks) >= MAX_PNG_CHUNKS or position + 12 > len(raw):
            _error("PNG chunk table is truncated or exceeds its limit")
        length, kind = struct.unpack_from(">I4s", raw, position)
        end = position + 12 + length
        if end > len(raw) or any(not (65 <= value <= 90 or 97 <= value <= 122) for value in kind):
            _error("PNG chunk bounds or type are invalid")
        payload = raw[position + 8:end - 4]
        if zlib.crc32(kind + payload) & 0xFFFFFFFF != struct.unpack_from(">I", raw, end - 4)[0]:
            _error("PNG chunk checksum is invalid")
        if kind in (b"acTL", b"fcTL", b"fdAT"):
            _error("Animated PNG requires an explicitly implemented image variant")
        if kind[0] & 32 == 0 and kind not in (b"IHDR", b"PLTE", b"IDAT", b"IEND"):
            _error("PNG contains an unsupported critical chunk")
        if kind == b"IHDR" and chunks:
            _error("PNG contains a duplicate or misplaced header")
        if kind in (b"iCCP", b"cHRM", b"gAMA", b"sRGB", b"sBIT") and (
                seen_idat or seen_palette):
            _error("PNG color metadata must precede palette and image data")
        if kind in (b"PLTE", b"bKGD", b"hIST", b"pHYs") and seen_idat:
            _error("PNG palette/display metadata must precede image data")
        if kind in (b"iCCP", b"zTXt"):
            separator = payload.find(b"\0")
            if (not 1 <= separator <= 79 or separator + 2 >= len(payload)
                    or payload[separator + 1] != 0):
                _error("PNG compressed metadata needs a keyword, compression method 0 and data")
            metadata_bytes += _compressed_metadata_size(payload[separator + 2:])
        elif kind == b"iTXt":
            keyword = payload.find(b"\0")
            if not 1 <= keyword <= 79 or keyword + 3 > len(payload):
                _error("PNG international text metadata has an invalid keyword or header")
            flag, method = payload[keyword + 1:keyword + 3]
            language = payload.find(b"\0", keyword + 3)
            translated = payload.find(b"\0", language + 1) if language >= 0 else -1
            if flag not in (0, 1) or method or language < 0 or translated < 0:
                _error("PNG international text metadata has invalid fields or compression")
            text = payload[translated + 1:]
            metadata_bytes += _compressed_metadata_size(text) if flag else len(text)
        elif kind == b"tEXt":
            keyword = payload.find(b"\0")
            if not 1 <= keyword <= 79:
                _error("PNG text metadata requires a bounded keyword and delimiter")
            metadata_bytes += len(payload) - keyword - 1
        if metadata_bytes > MAX_METADATA_BYTES:
            _error("PNG metadata exceeds its aggregate expanded byte budget", "limit")
        if kind == b"IDAT":
            if ended_idat:
                _error("PNG image-data chunks must be contiguous")
            seen_idat = True
        elif seen_idat:
            ended_idat = True
        if kind == b"PLTE":
            seen_palette = True
        chunks.append((kind, payload, raw[position:end]))
        position = end
        if kind == b"IEND":
            if length or not seen_idat:
                _error("PNG end marker or image-data table is invalid")
            break
    if (not chunks or chunks[0][0] != b"IHDR" or len(chunks[0][1]) != 13
            or chunks[-1][0] != b"IEND"):
        _error("PNG requires complete image and end headers")
    width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", chunks[0][1])
    _native_size(width, height, atlas)
    supported = {0: (1, 2, 4, 8), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8,), 6: (8, 16)}
    if depth not in supported.get(color, ()) or compression or filtering or interlace not in (0, 1):
        _error("PNG sample depth or encoding requires a dedicated image variant")
    if depth == 16 and interlace:
        _error("PNG16 Adam7 interlace requires a separately verified image variant")
    return width, height, color, tuple(chunks), raw[position:]


def decode_png_rgba(raw, *, atlas=False):
    """Return (width, height, immutable RGBA8 bytes) from a validated PNG.

    Normal frames retain SDK frame limits. Explicit ``atlas=True`` admits a
    native canvas up to the document pixel budget; RasterImageCodec splits
    that canvas into stable views before returning host image frames.
    """
    width, height, color, chunks, _ = _png_chunks(raw, atlas=atlas)
    if chunks[0][1][8] == 16:
        return width, height, png16.decode(width, height, color, chunks, maximum=MAX_VIEW_BYTES).rgba
    try:
        with Image.open(BytesIO(raw)) as image:
            if image.format != "PNG" or image.size != (width, height) or getattr(image, "n_frames", 1) != 1:
                _error("PNG frame does not match its image header")
            image.load()
            with image.convert("RGBA") as rgba:
                return width, height, rgba.tobytes()
    except _DECODER_ERRORS as error:
        if isinstance(error, GameAssetError):
            raise
        _error("PNG frame cannot be decoded")


def _write_png_chunk(output, kind, payload):
    output.write(struct.pack(">I4s", len(payload), kind))
    output.write(payload)
    output.write(struct.pack(">I", zlib.crc32(payload, zlib.crc32(kind))))


def _encode_png_up(width, height, pixels):
    """Stream validated RGBA8 rows through PNG Up with bounded filter scratch."""
    import numpy as np

    stride = width * 4
    source = np.frombuffer(pixels, dtype=np.uint8).reshape(height, stride)
    rows = min(height, _PNG_UP_BLOCK_BYTES // (stride + 1))
    scratch = np.empty((rows, stride + 1), dtype=np.uint8)
    scratch[:, 0] = 2
    scratch[0, 1:] = source[0]  # PNG defines the row above the first as all zeros.

    output = _BudgetBuffer(MAX_PNG_BYTES)
    output.write(PNG_SIGNATURE)
    _write_png_chunk(output, b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
    compressor = zlib.compressobj(level=1)
    for start in range(0, height, rows):
        end = min(start + rows, height)
        block = scratch[:end - start]
        # Subtract the previous *input* row modulo 256, even across blocks.
        first = max(1, start)
        np.subtract(source[first:end], source[first - 1:end - 1], out=block[first - start:, 1:])
        payload = compressor.compress(block)
        if payload:
            _write_png_chunk(output, b"IDAT", payload)
    _write_png_chunk(output, b"IDAT", compressor.flush())
    _write_png_chunk(output, b"IEND", b"")
    return output.getvalue()


def encode_rgba_png(width, height, pixels):
    """Encode bounded, untransformed RGBA8 bytes as a host PNG frame."""
    _size(width, height)
    if type(pixels) is not bytes or len(pixels) != width * height * 4:
        _error("RGBA pixels do not match the frame dimensions")
    if _PNG_UP_MIN_PIXELS <= width * height <= MAX_SINGLE_VIEW_PIXELS:
        try:
            return _encode_png_up(width, height, pixels)
        except (ImportError, MemoryError, OSError, RuntimeError, ValueError, zlib.error):
            # NumPy is optional. Pillow's adaptive filters can also fit frames
            # that exceeded the byte budget with the fixed Up filter.
            pass
    output = _BudgetBuffer(MAX_PNG_BYTES)
    # Immutable contiguous RGBA8 already has Pillow's native stride. Share
    # those bytes for the duration of save instead of copying a full bitmap.
    with Image.frombuffer("RGBA", (width, height), pixels, "raw", "RGBA", 0, 1) as image:
        image.save(output, format="PNG", compress_level=1)
    result = output.getvalue()
    if len(result) > MAX_PNG_BYTES:
        _error("Decoded PNG frame exceeds its byte budget", "limit")
    return result


def _png_display(raw, *, atlas=False):
    # Keep IDAT pixels, but do not leak EXIF orientation/ICC color transforms
    # into host display processing. Native metadata is retained separately.
    width, height, color, chunks, _ = _png_chunks(raw, atlas=atlas)
    if chunks[0][1][8] == 16:
        native = png16.decode(width, height, color, chunks, maximum=MAX_VIEW_BYTES)
        return encode_rgba_png(width, height, native.rgba)
    return PNG_SIGNATURE + b"".join(encoded for kind, _, encoded in chunks
                                    if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"))


def _png_rebuild(raw, pixels=None, *, image=None, atlas=False):
    width, height, color, chunks, trailer = _png_chunks(raw, atlas=atlas)
    limit = MAX_BYTES if atlas else MAX_PNG_BYTES
    if chunks[0][1][8] == 16:
        if image is not None and (image.size != (width, height) or image.mode != "RGBA"):
            _error("Native PNG16 reconstruction changed its canvas geometry", "contract")
        output = png16.rebuild(width, height, color, chunks, pixels if image is None else image.tobytes(),
                               maximum=MAX_VIEW_BYTES, output_limit=limit)
        if output is None:
            return raw
    elif image is None:
        output = encode_rgba_png(width, height, pixels)
    else:
        if image.size != (width, height) or image.mode != "RGBA":
            _error("Native PNG reconstruction changed its canvas geometry", "contract")
        buffer = _BudgetBuffer(limit)
        try:
            image.save(buffer, format="PNG", compress_level=1)
        except (OSError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            _error("Native PNG encoder cannot represent this canvas", "nonrepresentable")
        output = buffer.getvalue()
    _, _, _, rebuilt, _ = _png_chunks(output, atlas=atlas)
    before = []
    after = []
    seen_idat = False
    for kind, _, encoded in chunks:
        if kind == b"IDAT":
            seen_idat = True
        if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND", b"hIST", b"sBIT", b"bKGD"):
            continue
        if color in (0, 4) and kind == b"iCCP":
            continue  # A grayscale ICC profile is invalid for RGBA output.
        known = kind in (b"cHRM", b"gAMA", b"iCCP", b"sRGB", b"cICP", b"mDCV", b"cLLI",
                         b"pHYs", b"sPLT", b"tIME", b"iTXt", b"tEXt", b"zTXt", b"eXIf")
        if not known and not kind[3] & 32:
            continue  # PNG explicitly forbids copying unknown unsafe chunks after edits.
        (after if seen_idat else before).append(encoded)
    parts = [PNG_SIGNATURE]
    for kind, _, encoded in rebuilt:
        # The encoder may inherit ICC or EXIF metadata from
        # the display image. Only the original supplies native metadata.
        # Otherwise every round trip appends another color profile.
        if kind in (b"iCCP", b"eXIf"):
            continue
        if kind == b"IDAT":
            parts.extend(before)
            before.clear()
        if kind == b"IEND":
            parts.extend(after)
        parts.append(encoded)
    parts.append(trailer)
    if sum(map(len, parts)) > limit:
        _error("Rebuilt PNG exceeds its output byte budget", "limit")
    return b"".join(parts)


@dataclass(frozen=True)
class _WebP:
    width: int
    height: int
    subtype: bytes
    alpha: bool
    chunks: tuple
    trailer: bytes


def _webp_chunks(raw, *, atlas=False):
    """Validate still-image RIFF framing before invoking the native decoder."""
    if (type(raw) is not bytes or not 30 <= len(raw) <= MAX_BYTES
            or raw[:4] != b"RIFF" or raw[8:12] != b"WEBP"):
        _error("Configured WebP image needs a bounded RIFF/WEBP container")
    end = struct.unpack_from("<I", raw, 4)[0] + 8
    if end < 30 or end > len(raw) or end & 1:
        _error("WebP RIFF size exceeds its input or is not even")
    chunks = []
    position = 12
    while position < end:
        if len(chunks) >= 4096 or position + 8 > end:
            _error("WebP chunk table is truncated or exceeds its limit")
        kind, size = struct.unpack_from("<4sI", raw, position)
        payload_end = position + 8 + size
        padded_end = payload_end + (size & 1)
        if (padded_end > end or any(not 32 <= value <= 126 for value in kind)
                or (size & 1 and raw[payload_end] != 0)):
            _error("WebP chunk bounds, type or padding are invalid")
        if kind in (b"ANIM", b"ANMF"):
            _error("Animated WebP requires a dedicated frame/timing codec")
        chunks.append((kind, raw[position + 8:payload_end], raw[position:padded_end]))
        position = padded_end
    extended = [payload for kind, payload, _ in chunks if kind == b"VP8X"]
    images = [(kind, payload) for kind, payload, _ in chunks if kind in (b"VP8 ", b"VP8L")]
    if len(extended) > 1 or len(images) != 1:
        _error("Still WebP requires exactly one native image bitstream")
    canvas = None
    flags = 0
    if extended:
        header = extended[0]
        if chunks[0][0] != b"VP8X" or len(header) < 10 or header[0] & 0xC3 or header[1:4] != b"\0\0\0":
            _error("WebP extended flags or header order are unsupported")
        flags = header[0]
        canvas = (int.from_bytes(header[4:7], "little") + 1, int.from_bytes(header[7:10], "little") + 1)
    subtype, payload = images[0]
    if subtype == b"VP8L":
        if len(payload) < 5 or payload[0] != 0x2F:
            _error("WebP lossless image header is truncated or invalid")
        bits = struct.unpack_from("<I", payload, 1)[0]
        if bits >> 29:
            _error("WebP lossless bitstream version is unsupported")
        width, height = (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        alpha = bool(bits & (1 << 28))
    else:
        if len(payload) < 10 or payload[0] & 1 or payload[3:6] != b"\x9d\x01\x2a":
            _error("WebP lossy image requires a complete VP8 keyframe")
        width, height = (value & 0x3FFF for value in struct.unpack_from("<HH", payload, 6))
        alpha = any(kind == b"ALPH" for kind, _, _ in chunks)
    _native_size(width, height, atlas)
    if canvas is not None and canvas != (width, height):
        _error("WebP extended canvas differs from its still image")
    types = [kind for kind, _, _ in chunks]
    image_position = next(index for index, kind in enumerate(types) if kind in (b"VP8 ", b"VP8L"))
    for name, flag in ((b"ICCP", 0x20), (b"EXIF", 0x08), (b"XMP ", 0x04)):
        count = types.count(name)
        if count > 1 or bool(count) != bool(flags & flag):
            _error("WebP metadata chunks do not match its extended flags")
    if b"ICCP" in types and types.index(b"ICCP") > image_position:
        _error("WebP ICC profile must precede its image bitstream")
    if types.count(b"ALPH") > 1 or (b"ALPH" in types and (
            not extended or subtype != b"VP8 " or types.index(b"ALPH") >= image_position)):
        _error("WebP alpha chunks do not match its native image encoding")
    if extended and bool(flags & 0x10) != alpha:
        _error("WebP alpha hint differs from its extended feature flags")
    return _WebP(width, height, subtype, alpha, tuple(chunks), raw[end:])


def _webp_rebuild(raw, image, *, atlas=False):
    native = _webp_chunks(raw, atlas=atlas)
    if image.size != (native.width, native.height) or image.mode != "RGBA":
        _error("Native WebP reconstruction changed its canvas geometry", "contract")
    output = _BudgetBuffer(MAX_BYTES)
    try:
        # exact=True is essential: default WebP encoders can discard RGB under
        # zero alpha even in lossless mode. The SDK compares every RGBA sample.
        # For lossless WebP, quality is compression effort, not pixel quality.
        # The standard effort avoids extreme export time for large atlases.
        image.save(output, format="WEBP", lossless=True, exact=True, quality=80, method=4)
    except (OSError, ValueError) as error:
        if isinstance(error, GameAssetError):
            raise
        _error("Native WebP encoder cannot represent this canvas", "nonrepresentable")
    generated = _webp_chunks(output.getvalue(), atlas=atlas)
    if generated.subtype != b"VP8L":
        _error("WebP encoder did not produce the required lossless bitstream", "contract")
    image_chunk = next(encoded for kind, _, encoded in generated.chunks if kind == b"VP8L")
    extended = next((payload for kind, payload, _ in native.chunks if kind == b"VP8X"), None)
    parts = []
    if extended is not None:
        flags = (0x20 if any(kind == b"ICCP" for kind, _, _ in native.chunks) else 0)
        flags |= 0x08 if any(kind == b"EXIF" for kind, _, _ in native.chunks) else 0
        flags |= 0x04 if any(kind == b"XMP " for kind, _, _ in native.chunks) else 0
        flags |= 0x10 if generated.alpha else 0
        payload = bytes([flags]) + extended[1:]
        parts.append(b"VP8X" + struct.pack("<I", len(payload)) + payload + (b"\0" if len(payload) & 1 else b""))
    inserted = False
    for kind, _, encoded in native.chunks:
        if kind == b"VP8X":
            continue
        if kind in (b"ALPH", b"VP8 ", b"VP8L"):
            if not inserted:
                parts.append(image_chunk)
                inserted = True
        else:
            parts.append(encoded)
    size = 4 + sum(map(len, parts))
    if size + 8 + len(native.trailer) > MAX_BYTES:
        _error("Rebuilt WebP exceeds its native output budget", "limit")
    result = b"RIFF" + struct.pack("<I", size) + b"WEBP" + b"".join(parts) + native.trailer
    with _native_rgba(result, "webp", atlas=atlas) as verified:
        if not _same_pixels(image, verified, _atlas_layout(native.width, native.height)):
            _error("Native WebP failed its exact RGBA verification", "verify")
    return result


@dataclass(frozen=True)
class _Bmp:
    width: int
    height: int
    top_down: bool
    offset: int
    stride: int
    bits: int
    masks: tuple
    palette: tuple


def _bmp_header(raw, *, atlas=False):
    """Admit explicit uncompressed Windows BMP layouts before pixel allocation.

    Microsoft BITMAPINFOHEADER/V4/V5 define row alignment, signed height and
    bit masks. The 24-bit BITMAPCOREHEADER has unsigned bottom-up dimensions.
    Other core bit depths, RLE and embedded JPEG/PNG need separate codecs.
    Unknown header fields, gaps, row padding, unused bits and trailers stay untouched.
    https://learn.microsoft.com/windows/win32/api/wingdi/ns-wingdi-bitmapv5header
    """
    if type(raw) is not bytes or not 26 <= len(raw) <= MAX_BYTES or raw[:2] != b"BM":
        _error("Configured BMP image needs bounded native BM bytes")
    file_size, offset, dib = (struct.unpack_from("<I", raw, at)[0] for at in (2, 10, 14))
    if dib == 12:
        width, height, planes, bits = struct.unpack_from("<HHHH", raw, 18)
        _native_size(width, height, atlas)
        if planes != 1 or bits != 24:
            _error("BMP core header requires one plane and 24-bit RGB")
        stride = ((width * 24 + 31) // 32) * 4
        end = offset + stride * height
        if offset < 26 or end > len(raw) or not end <= file_size <= len(raw):
            _error("BMP core header or pixel bounds are inconsistent")
        return _Bmp(width, height, False, offset, stride, bits, (0xFF0000, 0xFF00, 0xFF, 0), ())
    if len(raw) < 54:
        _error("BMP Windows header is truncated")
    if dib not in (40, 52, 56, 108, 124) or 14 + dib > len(raw):
        _error("BMP requires a supported Windows DIB header")
    width, signed_height, planes, bits, compression, image_size = struct.unpack_from("<iiHHII", raw, 18)
    height = abs(signed_height)
    _native_size(width, height, atlas)
    if planes != 1 or bits not in (1, 4, 8, 16, 24, 32) or compression not in (0, 3):
        _error("BMP bit depth or compression requires a dedicated image variant")
    if compression == 3 and bits not in (16, 32):
        _error("BMP bitfields require a 16-bit or 32-bit Windows layout")
    start = 14 + dib
    if compression == 3:
        mask_at = 54
        count = 4 if dib >= 56 else 3
        if dib == 40:
            start += 12
        if mask_at + count * 4 > len(raw):
            _error("BMP bit masks are truncated")
        masks = struct.unpack_from("<" + "I" * count, raw, mask_at)
        if count == 3:
            masks += (0,)
        combined = 0
        for mask in masks:
            if mask:
                shifted = mask >> ((mask & -mask).bit_length() - 1)
                if mask >= 1 << bits or mask & combined or shifted & (shifted + 1):
                    _error("BMP bit masks must be bounded, contiguous and distinct")
            combined |= mask
        if not all(masks[:3]):
            _error("BMP requires explicit nonempty RGB masks")
        if bits == 16 and masks not in ((0x7C00, 0x3E0, 0x1F, 0), (0xF800, 0x7E0, 0x1F, 0)):
            _error("BMP 16-bit masks require an explicitly supported RGB555/RGB565 layout")
        if bits == 32 and any(mask not in (0, 0xFF, 0xFF00, 0xFF0000, 0xFF000000) for mask in masks):
            _error("BMP 32-bit masks require complete byte-aligned channels")
    elif bits == 16:
        masks = (0x7C00, 0x3E0, 0x1F, 0)
    else:
        masks = (0xFF0000, 0xFF00, 0xFF, 0)
    colors = struct.unpack_from("<I", raw, 46)[0]
    count = colors or (1 << bits if bits <= 8 else 0)
    if count > (1 << bits if bits <= 8 else 256):
        _error("BMP palette exceeds its native color budget", "limit")
    palette_end = start + count * 4
    stride = ((width * bits + 31) // 32) * 4
    end = offset + stride * height
    # Some BI_RGB files include a two-byte NUL terminator in biSizeImage.
    # Admit only the fully bounded observed layout; retain both header and
    # terminator byte-for-byte when rebuilding the pixels.
    terminated = (dib == 40 and compression == 0 and bits in (24, 32)
                  and image_size == stride * height + 2
                  and end + 2 == file_size == len(raw) and raw[end:end + 2] == b"\0\0")
    if (offset < palette_end or end > len(raw) or not end <= file_size <= len(raw)
            or (image_size not in (0, stride * height) and not terminated)):
        _error("BMP header, palette or pixel bounds are inconsistent")
    if dib == 124:
        profile, profile_size = struct.unpack_from("<II", raw, 14 + 112)
        if bool(profile) != bool(profile_size):
            _error("BMP color profile address and length must be present together")
        if profile:
            profile_start, profile_end = 14 + profile, 14 + profile + profile_size
            if (profile_start < palette_end or profile_end > file_size
                    or (profile_start < end and profile_end > offset)):
                _error("BMP color profile overlaps its pixels or exceeds the file")
    palette = tuple((raw[pos + 2], raw[pos + 1], raw[pos], 255)
                    for pos in range(start, palette_end, 4)) if bits <= 8 else ()
    if bits <= 8 and count < 1 << bits:
        for row in range(height):
            for x in range(width):
                value = raw[offset + row * stride + (x * bits // 8)]
                index = (value >> (8 - bits - (x * bits % 8))) & ((1 << bits) - 1)
                if index >= count:
                    _error("BMP pixels reference an absent palette entry")
    return _Bmp(width, height, signed_height < 0, offset, stride, bits, masks, palette)


def _bmp_rebuild(raw, image, *, atlas=False):
    native = _bmp_header(raw, atlas=atlas)
    if image.size != (native.width, native.height) or image.mode != "RGBA":
        _error("Native BMP reconstruction changed its canvas geometry", "contract")
    if not native.masks[3] and image.getextrema()[3] != (255, 255):
        _error("This native BMP layout cannot represent alpha edits", "nonrepresentable")
    output = bytearray(raw)
    palette = {bytes(color): index for index, color in reversed(tuple(enumerate(native.palette)))}
    channels = tuple((mask, (mask & -mask).bit_length() - 1, mask >> ((mask & -mask).bit_length() - 1))
                     if mask else (0, 0, 0) for mask in native.masks)
    combined = native.masks[0] | native.masks[1] | native.masks[2] | native.masks[3]
    for y in range(native.height):
        row = y if native.top_down else native.height - y - 1
        start = native.offset + row * native.stride
        with image.crop((0, y, native.width, y + 1)) as line:
            pixels = line.tobytes()
        if native.bits == 24:
            output[start:start + native.width * 3:3] = pixels[2::4]
            output[start + 1:start + native.width * 3:3] = pixels[1::4]
            output[start + 2:start + native.width * 3:3] = pixels[0::4]
            continue
        if native.bits == 32:
            for channel, (mask, shift, _) in enumerate(channels):
                if mask:
                    byte = shift // 8
                    output[start + byte:start + native.width * 4:4] = pixels[channel::4]
            continue
        for x in range(native.width):
            pixel = pixels[x * 4:x * 4 + 4]
            at = start + x * native.bits // 8
            if native.bits <= 8:
                shift = 8 - native.bits - (x * native.bits % 8)
                old_index = (output[at] >> shift) & ((1 << native.bits) - 1)
                if bytes(native.palette[old_index]) == pixel:
                    continue  # Duplicate-color palette indices can carry native meaning.
                index = palette.get(pixel)
                if index is None:
                    _error("This edit needs a color outside the native BMP palette", "nonrepresentable")
                mask = ((1 << native.bits) - 1) << shift
                output[at] = (output[at] & ~mask) | (index << shift)
            else:
                size = native.bits // 8
                value = int.from_bytes(output[at:at + size], "little") & ~combined
                for component, (mask, shift, maximum) in zip(pixel, channels):
                    if mask:
                        value |= ((component * maximum + 127) // 255) << shift
                output[at:at + size] = value.to_bytes(size, "little")
    result = bytes(output)
    with _native_rgba(result, "bmp", atlas=atlas) as verified:
        if not _same_pixels(image, verified, _atlas_layout(native.width, native.height)):
            _error("This edit cannot be represented exactly by the native BMP masks", "nonrepresentable")
    return result


def _native_rgba(raw, selected, *, atlas=False):
    if selected == "png":
        width, height, color, chunks, _ = _png_chunks(raw, atlas=atlas)
        if chunks[0][1][8] == 16:
            native = png16.decode(width, height, color, chunks, maximum=MAX_VIEW_BYTES)
            return Image.frombytes("RGBA", (width, height), native.rgba)
        expected = "PNG"
    elif selected == "webp":
        native = _webp_chunks(raw, atlas=atlas)
        width, height, expected = native.width, native.height, "WEBP"
    elif selected == "bmp":
        native = _bmp_header(raw, atlas=atlas)
        width, height, expected = native.width, native.height, "BMP"
        if native.palette:
            # Preserve the declared index bit depth. Some BMP decoders infer
            # a 1-bit raw layout from a two-entry grayscale palette even when
            # the file explicitly stores 4/8-bit indexes.
            try:
                mode = "P" if native.bits == 8 else f"P;{native.bits}"
                end = native.offset + native.stride * native.height
                with Image.frombytes("P", (width, height), raw[native.offset:end], "raw", mode,
                                     native.stride, 1 if native.top_down else -1) as image:
                    image.putpalette(bytes(value for color in native.palette for value in color[:3]), "RGB")
                    return image.convert("RGBA")
            except _DECODER_ERRORS as error:
                raise GameAssetError("image", "Native BMP palette cannot be decoded") from error
    else:
        if type(raw) is not bytes or not 4 <= len(raw) <= MAX_BYTES or not raw.startswith(b"\xff\xd8"):
            _error("Configured JPEG image needs bounded native JPEG bytes")
        width = height = None
        expected = "JPEG"
    try:
        with Image.open(BytesIO(raw)) as image:
            if image.format != expected or getattr(image, "n_frames", 1) != 1:
                _error("Configured raster image has an incompatible container")
            if width is not None and image.size != (width, height):
                _error("PNG image does not match its native header")
            _native_size(*image.size, atlas)
            image.load()
            return image.convert("RGBA")
    except _DECODER_ERRORS as error:
        if isinstance(error, GameAssetError):
            raise
        _error("Native raster image cannot be decoded")


def _jpeg_pixels(raw):
    with _native_rgba(raw, "jpeg") as image:
        return *image.size, image.tobytes()


def _same_pixels(left, right, layout):
    if left.size != right.size or left.mode != "RGBA" or right.mode != "RGBA":
        return False
    for _key, x, y, width, height in layout:
        with left.crop((x, y, x + width, y + height)) as a, right.crop((x, y, x + width, y + height)) as b:
            if a.tobytes() != b.tobytes():
                return False
    return True


def _jpeg_rebuild(raw, width, height, pixels=None, *, image=None, atlas=False):
    # JPEG is lossy. Preserve native format and refuse edits that cannot be
    # represented exactly, rather than reporting a false lossless roundtrip.
    edited = Image.frombytes("RGBA", (width, height), pixels) if image is None else image
    try:
        if edited.size != (width, height) or edited.mode != "RGBA":
            _error("Native JPEG reconstruction changed its canvas geometry", "contract")
        if edited.getextrema()[3] != (255, 255):
            _error("JPEG cannot represent an alpha-channel edit", "nonrepresentable")
        with Image.open(BytesIO(raw)) as original:
            info = {key: original.info[key] for key in ("icc_profile", "exif", "comment", "dpi") if key in original.info}
        output = _BudgetBuffer(MAX_BYTES)
        with edited.convert("RGB") as rgb:
            try:
                rgb.save(output, format="JPEG", quality=100, subsampling=0, **info)
            except (OSError, ValueError) as error:
                if isinstance(error, GameAssetError):
                    raise
                _error("Native JPEG encoder cannot represent this canvas", "nonrepresentable")
        result = output.getvalue()
        with _native_rgba(result, "jpeg", atlas=atlas) as verified:
            if not _same_pixels(edited, verified, _atlas_layout(width, height)):
                _error("This edit cannot be represented exactly in native JPEG; use a lossless game asset variant", "nonrepresentable")
        return result
    finally:
        if image is None:
            edited.close()


@dataclass(frozen=True)
class _Atlas:
    width: int
    height: int
    layout: tuple


@dataclass(frozen=True)
class _Snapshot:
    codec_id: str
    version: str
    raw: bytes
    config: str
    native: _Atlas
    frames: tuple


class RasterImageCodec:
    """Native PNG/JPEG/WebP/BMP with deterministic, reversible atlas views.

    ``codec_id`` belongs to the registering plugin. Configuration selects one
    explicit native format. WebP edits always encode lossless VP8L; unchanged
    files retain their exact original bytes, including lossy VP8 input.
    """
    api_version = 1
    can_write = True
    parallel_decode = True

    def __init__(self, codec_id, version="1.0.0"):
        self.codec_id = asset_identity(codec_id)
        self.version = asset_version(version)

    @staticmethod
    def _config(config):
        if (not isinstance(config, Mapping) or set(config) != {"format"}
                or type(config["format"]) is not str or config["format"] not in ("png", "jpeg", "webp", "bmp")):
            _error("Select an explicit raster image format: png, jpeg, webp or bmp", "config")
        return config["format"]

    def _selected(self, config):
        selected = self._config(config)
        if selected == "webp" and not features.check("webp"):
            _error("WebP requires a Pillow installation with libwebp support", "dependency")
        return selected

    def validate_config(self, config):
        self._selected(config)

    def decode(self, raw, config):
        selected = self._selected(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_BYTES:
            _error("Raster native image exceeds the byte budget", "limit")
        # A native sprite atlas remains one native image. Host frames are stable
        # spatial views, not new files, resized artwork or a new wire format.
        with _native_rgba(raw, selected, atlas=True) as image:
            width, height = image.size
            layout = _atlas_layout(width, height)
            frames, view_bytes = [], 0
            for key, x, y, frame_width, frame_height in layout:
                if len(layout) == 1 and selected == "png":
                    png = _png_display(raw, atlas=True)
                else:
                    with image.crop((x, y, x + frame_width, y + frame_height)) as tile:
                        png = encode_rgba_png(frame_width, frame_height, tile.tobytes())
                view_bytes += len(png)
                if view_bytes > MAX_VIEW_BYTES:
                    _error("Native atlas views exceed their aggregate byte budget", "limit")
                frame_state = MappingProxyType({"format": selected, "x": x, "y": y,
                                               "native_width": width, "native_height": height})
                frames.append(ImageFrame(key, png, frame_width, frame_height, state=frame_state))
        frames = tuple(frames)
        return ImageDocument(self.codec_id, raw, frames,
                             state=_Snapshot(self.codec_id, self.version, raw, selected, _Atlas(width, height, layout), frames))

    def _encode_raster(self, state, replacements):
        atlas = state.native
        if type(atlas) is not _Atlas:
            _error("Native raster export requires its original spatial snapshot", "contract")
        changes = {}
        for frame in state.frames:
            if frame.frame_id not in replacements:
                continue
            replacement = replacements[frame.frame_id]
            if type(replacement) is not bytes:
                _error("Native tile replacements must be immutable PNG bytes", "contract")
            if replacement == frame.png:
                continue
            width, height, pixels = decode_png_rgba(replacement)
            if (width, height) != (frame.width, frame.height):
                _error("Replacement must retain its native tile dimensions")
            if pixels != decode_png_rgba(frame.png)[2]:
                changes[frame.frame_id] = replacement
        if not changes:
            return state.raw
        with _native_rgba(state.raw, state.config, atlas=True) as image:
            if image.size != (atlas.width, atlas.height):
                _error("Native raster canvas differs from its original snapshot", "contract")
            for key, x, y, width, height in atlas.layout:
                if key not in changes:
                    continue
                _, _, pixels = decode_png_rgba(changes[key])
                with Image.frombytes("RGBA", (width, height), pixels) as tile:
                    image.paste(tile, (x, y))
            if state.config == "png":
                return _png_rebuild(state.raw, image=image, atlas=True)
            if state.config == "webp":
                return _webp_rebuild(state.raw, image=image, atlas=True)
            if state.config == "bmp":
                return _bmp_rebuild(state.raw, image, atlas=True)
            return _jpeg_rebuild(state.raw, atlas.width, atlas.height, image=image, atlas=True)

    def encode(self, document, replacements, config):
        selected = self._selected(config)
        if type(document) is not ImageDocument or document.codec_id != self.codec_id or type(document.state) is not _Snapshot:
            _error("Raster image export requires an original codec snapshot", "contract")
        state = document.state
        if selected != state.config or state.codec_id != self.codec_id or state.version != self.version:
            _error("Raster image export must retain the snapshot configuration", "config")
        if (document.raw != state.raw or document.frames != state.frames
                or any(a.state != b.state for a, b in zip(document.frames, state.frames))):
            _error("Raster image snapshot was modified", "contract")
        if not isinstance(replacements, Mapping) or any(type(key) is not str for key in replacements):
            _error("Raster replacements must be a frame-id mapping")
        if set(replacements) - {frame.frame_id for frame in state.frames}:
            _error("Replacement references an unknown Raster image frame")
        if not replacements:
            return state.raw
        return self._encode_raster(state, replacements)
