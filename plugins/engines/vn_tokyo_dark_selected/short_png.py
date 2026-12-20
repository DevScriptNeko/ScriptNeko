# SPDX-License-Identifier: GPL-3.0-only
"""Lossless, equal-extent PNG replacement for an explicit Tokyo Dark image slot."""

from binascii import crc32
from io import BytesIO
from struct import Struct
import zlib

from PIL import Image

from scriptneko.sdk import GameAssetError, RasterImageCodec


PNG = b'\x89PNG\r\n\x1a\n'
PAD = b'snPD'
MAX_NATIVE_BYTES = 65535
CODEC = 'vn_tokyo_dark_selected:short-png-exact-extent'
PROFILE = ('profile_tokyo_dark_combined:en-windows-short-sign-png', '1.10.0')
STOCK = {
    'package.nw/shinjukustreetroadsign-sheet0.png': (32408, '82bde5fcbe950d6276e6bf28383d0570a36d04cae9bf1bc0549934f1ac3d3f3f'),
    'package.nw/shinjukustreetbluesmallsign-sheet0.png': (19070, 'c7672e0e95706f135199a65e2ad4c83057c02718bd371598e0767327951ec41d'),
}
HEADER = Struct('>IIBBBBB')
U32 = Struct('>I')
ORIGINAL_CHUNKS = frozenset((b'IHDR', b'PLTE', b'tRNS', b'IDAT', b'IEND',
    b'gAMA', b'sRGB', b'pHYs', b'cHRM', b'iCCP', b'tEXt', b'iTXt'))
MAX_PIXELS = 2_100_000


def refuse(message):
    raise GameAssetError('short_png', message)


def chunk(tag, payload):
    return U32.pack(len(payload)) + tag + payload + U32.pack(crc32(tag + payload))


def chunks(raw, *, original=False):
    allowed = ORIGINAL_CHUNKS if original else ORIGINAL_CHUNKS | {PAD}
    if raw[:8] != PNG:
        refuse('Expected a native static PNG')
    result, offset = [], 8
    while offset + 12 <= len(raw):
        length, = U32.unpack_from(raw, offset)
        end = offset + 12 + length
        if end > len(raw):
            refuse('Invalid native PNG chunk size')
        tag, payload = raw[offset + 4:offset + 8], raw[offset + 8:end - 4]
        record = raw[offset:end]
        if tag not in allowed or record != chunk(tag, payload):
            refuse('Native PNG contains an unqualified chunk or an invalid checksum')
        result.append((tag, payload, record))
        offset = end
        if tag == b'IEND':
            break
    ids = [i for i, (tag, _, _) in enumerate(result) if tag == b'IDAT']
    if (offset != len(raw) or not result or result[0][0] != b'IHDR' or result[-1][0:2] != (b'IEND', b'')
            or len(result[0][1]) != HEADER.size or not ids or ids != list(range(ids[0], ids[-1] + 1))):
        refuse('Invalid native PNG layout')
    return result


def pixels(raw):
    with Image.open(BytesIO(raw), formats=('PNG',)) as native, native.convert('RGBA') as rgba:
        return rgba.size, rgba.tobytes()


def indexed_pixels(original, original_chunks, desired):
    palette, = [payload for tag, payload, _ in original_chunks if tag == b'PLTE']
    alphas = [payload for tag, payload, _ in original_chunks if tag == b'tRNS']
    alpha = alphas[0] if alphas else b''
    colors = tuple(palette[offset:offset + 3] + bytes((alpha[i] if i < len(alpha) else 255,))
                   for i, offset in enumerate(range(0, len(palette), 3)))
    lookup = {color: index for index, color in reversed(tuple(enumerate(colors)))}
    if original.mode != 'P':
        refuse('Expected the original indexed PNG')
    indices = bytearray(original.tobytes())
    for index, color_index in enumerate(indices):
        color = desired[index * 4:index * 4 + 4]
        if color != colors[color_index]:
            if color not in lookup:
                refuse('Indexed replacement uses colors outside the original RGBA palette')
            indices[index] = lookup[color]
    return bytes(indices)


def deflate(filtered):
    for strategy in (zlib.Z_DEFAULT_STRATEGY, zlib.Z_FILTERED, zlib.Z_RLE):
        compressor = zlib.compressobj(9, zlib.DEFLATED, 15, 9, strategy)
        yield compressor.compress(filtered) + compressor.flush()


def compressed_planes(image, bits, expected_header):
    if image.mode == 'P' and bits == 8:
        indices = image.tobytes()
        stride = image.width
        unfiltered = b''.join(b'\0' + indices[i:i + stride] for i in range(0, len(indices), stride))
        yield from deflate(unfiltered)
    for optimize in (True, False):
        with BytesIO() as bytes_out:
            image.save(bytes_out, format='PNG', bits=bits, optimize=optimize, compress_level=9)
            # The generated PNG is transient. Only its new IDAT plane enters the native layout.
            generated = chunks(bytes_out.getvalue())
        if generated[0][1] != expected_header:
            refuse('Replacement PNG cannot use the original storage format')
        plane = b''.join(payload for tag, payload, _ in generated if tag == b'IDAT')
        yield plane
        yield from deflate(zlib.decompress(plane))


def replace_exact(original, target):
    if type(original) is not bytes or not 0 < len(original) <= MAX_NATIVE_BYTES:
        refuse('Native short PNG must start within the fixed-size transport bound')
    native = chunks(original, original=True)
    native_header = native[0][1]
    width, height, depth, color, compression, filter_type, interlace = HEADER.unpack(native_header)
    if not (0 < width * height <= MAX_PIXELS and (compression, filter_type, interlace) == (0, 0, 0)
            and (color == 6 and depth == 8 or color == 3 and depth in (1, 2, 4, 8))):
        refuse('The installed native PNG format is outside this exact short-slot scope')
    uploaded_size, uploaded_pixels = pixels(target)
    if uploaded_size != (width, height):
        refuse('Uploaded PNG must keep the original dimensions')
    if pixels(original) == (uploaded_size, uploaded_pixels):
        return original
    with Image.open(BytesIO(original), formats=('PNG',)) as before:
        if color == 3:
            palette_pixels = indexed_pixels(before, native, uploaded_pixels)
            image = Image.frombytes('P', before.size, palette_pixels)
            image.putpalette(before.getpalette())
        else:
            image = Image.frombytes('RGBA', before.size, uploaded_pixels)
        with image:
            return build(original, native, image, depth, native_header, uploaded_size, uploaded_pixels)


def build(original, native, image, depth, native_header, uploaded_size, uploaded_pixels):
    first_idat = next(index for index, (tag, _, _) in enumerate(native) if tag == b'IDAT')
    prefix = PNG + b''.join(record for _, _, record in native[:first_idat])
    suffix = b''.join(record for tag, _, record in native[first_idat:] if tag not in (b'IDAT', b'IEND'))
    for plane in compressed_planes(image, depth, native_header):
        raw_without_iend = prefix + chunk(b'IDAT', plane) + suffix
        remaining = len(original) - len(raw_without_iend) - 12
        if remaining and remaining < 12:
            continue
        padding = chunk(PAD, bytes(remaining - 12)) if remaining else b''
        result = raw_without_iend + padding + chunk(b'IEND', b'')
        if len(result) != len(original) or pixels(result) != (uploaded_size, uploaded_pixels):
            refuse('Equal-extent PNG verification differs from the requested image')
        return result
    refuse('Edited pixels cannot fit the original PNG byte length without loss')


class TokyoShortPng(RasterImageCodec):
    """Use ordinary lossless atlas edits, then preserve the pinned native PNG extent."""

    def encode(self, document, replacements, config):
        standard = super().encode(document, replacements, config)
        if standard == document.raw:
            return standard
        return replace_exact(document.raw, standard)
