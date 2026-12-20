# SPDX-License-Identifier: GPL-3.0-only
"""Preserve the exact Amrilato ICNS JPEG-2000 wrapper around lossless icon edits."""

from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import Struct

from PIL import Image

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


CONFIG = {'variant': 'amrilato-ic08-jp2-rgba-v1'}
SIZE = 256
MAX_ICON_BYTES = 2 * 1024**2
BOX = Struct('>I4s')
ICNS = Struct('>4sI')
MARKER = Struct('>HH')
# Header identity pins the native dimensions, 8-bit components, sRGB and
# channel association. No graphical bytes or published game code are stored.
BOX_PREFIX_SHA256 = '0e1b02ddc1c506816c0b4904ec4c0458c6fd337e5c8c9ea6553639ae2c94375c'
MARKER_PINS = (
    (0xff51, '3c9bd094c2e09c7f62511a15207d99aade49acb9d3d5fbaaad4c9bd0141bc6b1'),
    (0xff52, '3cda6a4f8071bbaa972b17d4e2f5f2e65a1e12a310b08bf304b10a6c763cebf2'),
    (0xff5c, '13a4f0007c07187e1023a70fd7aa89ced73be0f5a4e2e5ee9782fad9e98a5296'),
)


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code, message)


def unpack_icon(raw):
    require(type(raw) is bytes and 16 < len(raw) <= MAX_ICON_BYTES, 'image', 'Invalid bounded ICNS source')
    require(ICNS.unpack_from(raw) == (b'icns', len(raw)) and ICNS.unpack_from(raw, 8) == (b'ic08', len(raw)-8),
            'image', 'Expected one native ICNS ic08 member')
    jp2 = raw[16:]
    cursor = 0
    for wanted in (b'jP  ', b'ftyp', b'jp2h', b'jp2c'):
        require(cursor + BOX.size <= len(jp2), 'image', 'Truncated JPEG-2000 box')
        length, name = BOX.unpack_from(jp2, cursor)
        require(name == wanted and BOX.size < length <= len(jp2)-cursor, 'variant', 'Unexpected JPEG-2000 box')
        if name == b'jp2c':
            prefix, payload = jp2[:cursor], jp2[cursor+BOX.size:cursor+length]
        cursor += length
    require(cursor == len(jp2) and sha256(prefix).hexdigest() == BOX_PREFIX_SHA256,
            'variant', 'Unexpected ICNS JP2 color, alpha or length metadata')
    return prefix, payload


def tile_at(payload):
    require(payload.startswith(b'\xff\x4f') and payload.endswith(b'\xff\xd9'), 'image', 'JPEG-2000 codestream markers are incomplete')
    cursor = 2
    for wanted, expected in (*MARKER_PINS, (0xff64, None)):
        require(cursor + MARKER.size <= len(payload), 'image', 'Truncated JPEG-2000 main header')
        marker, size = MARKER.unpack_from(payload, cursor)
        stop = cursor + 2 + size
        require(marker == wanted and 2 <= size and stop <= len(payload), 'variant', 'Unknown JPEG-2000 main header')
        require(expected is None or sha256(payload[cursor+4:stop]).hexdigest() == expected,
                'variant', 'JPEG-2000 coding parameters differ from the stock reversible layout')
        cursor = stop
    require(cursor + 14 < len(payload) and payload[cursor:cursor+6] == b'\xff\x90\x00\x0a\x00\x00',
            'variant', 'Expected one native JPEG-2000 tile')
    extent = int.from_bytes(payload[cursor+6:cursor+10], 'big')
    require(payload[cursor+10:cursor+14] == b'\x00\x01\xff\x93' and extent == len(payload)-cursor-2,
            'variant', 'Unexpected JPEG-2000 tile part count or extent')
    return cursor


def pixels(raw):
    _, payload = unpack_icon(raw)
    tile_at(payload)
    try:
        with Image.open(BytesIO(raw[16:]), formats=['JPEG2000']) as image:
            require(image.mode == 'RGBA' and image.size == (SIZE, SIZE), 'variant', 'Expected a 256×256 RGBA icon')
            return image.tobytes()
    except (OSError, ValueError) as error:
        raise GameAssetError('image', 'JPEG-2000 icon decoding failed') from error


def replace_pixels(raw, replacement):
    metadata, payload = unpack_icon(raw)
    start = tile_at(payload)
    with BytesIO() as data:
        try:
            Image.frombytes('RGBA', (SIZE, SIZE), replacement).save(data, format='JPEG2000', irreversible=False, no_jp2=True)
        except (OSError, ValueError) as error:
            raise GameAssetError('image', 'Lossless JPEG-2000 icon encoding failed') from error
        new = data.getvalue()
    rebuilt = payload[:start] + new[tile_at(new):]
    jp2 = metadata + BOX.pack(len(rebuilt)+8, b'jp2c') + rebuilt
    raw = ICNS.pack(b'icns', len(jp2)+16) + ICNS.pack(b'ic08', len(jp2)+8) + jp2
    require(pixels(raw) == replacement, 'nonrepresentable', 'Fresh native JPEG-2000 pixels differ from the replacement')
    return raw


class AmrilatoJP2Icon:
    api_version = 1
    codec_id = 'vn_renpy_container:amrilato-jp2-icns'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and config == CONFIG, 'config', 'Select the exact Amrilato ICNS variant')

    def decode(self, raw, config):
        self.validate_config(config)
        return ImageDocument(self.codec_id, raw, (ImageFrame('ic08', encode_rgba_png(SIZE, SIZE, pixels(raw)), SIZE, SIZE),))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id == self.codec_id and isinstance(replacements, Mapping),
                'contract', 'Select an original Amrilato ICNS snapshot')
        original = self.decode(document.raw, config)
        require(document.frames == original.frames, 'contract', 'The ICNS image snapshot differs from the native source')
        require(replacements.keys() <= {'ic08'}, 'unknown_frame', 'The ICNS contains exactly one editable frame')
        if 'ic08' not in replacements:
            return document.raw
        width, height, replacement = decode_png_rgba(replacements['ic08'])
        require((width, height) == (SIZE, SIZE), 'dimensions', 'Keep the original ICNS dimensions')
        if replacement == decode_png_rgba(original.frames[0].png)[2]:
            return document.raw
        return replace_pixels(document.raw, replacement)
