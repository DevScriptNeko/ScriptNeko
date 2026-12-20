# SPDX-License-Identifier: GPL-3.0-only
"""Bounded PE icon editing for the exact local EPHEMERAL Steam launcher."""

from binascii import crc32
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import pack, unpack_from

from PIL import Image

from plugins.vn_gamemaker_txtr.prefix_wire import PAD, SIGNATURE, png_info
from plugins.vn_nknoevl_extra.lucy_pe_resources import PEPictureArchive, VARIANT, read_all
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


PROVIDER = 'vn_ephemeral_exact_shell'
OWNER = 'profile_ephemeral_exact_shell'
PROFILE = (f'{OWNER}:windows-886730-stock-icon-group', '1.0.0')
FILENAME = 'ephemeral.exe'
STOCK = '0907fdff52c44950ea2a2ffeb993cb12a3a0f172e35aa39109974e333ee9c38d'
SIZE = 4_483_440
GROUP_ID = 101
LANG = 1041
PALETTE_SLOT_16 = (4097424, 1384)
PALETTE_SLOT_48 = (4098808, 3752)
PNG_AT, PNG_SIZE = 4102560, 154738
PNG_HEAD_SIZE = 123
PNG_TAIL = b'\0\0\0\0IEND\xaeB`\x82'
PNG_HEAD = 'e1f6998c116162df0b70accb0725a1ef23d06265c390aa088f15fb24a43e63cf'
PNG_ALPHA = 'eacdc3df8c37e842f4803796d13b2f67ba5b10943b3e3ef7bff1fe57aeefbeda'
SLOT_MEMBERS = ((f'ICON/1/{LANG}', PALETTE_SLOT_16), (f'ICON/2/{LANG}', PALETTE_SLOT_48),
                (f'ICON/3/{LANG}', (PNG_AT, PNG_SIZE)))
MUTABLE = ((4098488, 4098744), (4099872, 4102176), (PNG_AT+PNG_HEAD_SIZE, PNG_AT+PNG_SIZE-len(PNG_TAIL)))
IMMUTABLE = '19a71b16075d9d3846398ed522eb09622faf632e15529a2bcc0c99a60e01d815'
PNG_CONFIG = {'variant': 'ephemeral-fixed-gld3-clear-rgba8-v1'}
ARCHIVE_CONFIG = {'variant': VARIANT}


def sha(raw):
    return sha256(raw).hexdigest()


def require(value, code, message):
    if not value:
        raise GameAssetError(code, message)


def png_pixels(raw):
    require(len(raw) == PNG_SIZE and raw.startswith(SIGNATURE) and raw.endswith(PNG_TAIL)
            and sha(raw[:PNG_HEAD_SIZE]) == PNG_HEAD, 'edition', 'Select the original clear GLD3 icon layout')
    # The pinned header contains a GLD3 tpNG block with password and alternate-alpha flags both clear.
    cursor = PNG_HEAD_SIZE
    stop = len(raw) - len(PNG_TAIL)
    idats = 0
    while cursor < stop:
        require(stop - cursor >= 12, 'image', 'The embedded launcher PNG is truncated')
        length, kind = unpack_from('>I4s', raw, cursor)
        end = cursor + length + 12
        require(end <= stop and crc32(raw[cursor+4:end-4]) == unpack_from('>I', raw, end-4)[0],
                'image', 'The embedded launcher PNG chunk is malformed')
        if kind == PAD:
            require(end == stop and not any(raw[cursor+8:end-4]), 'image', 'Unexpected private PNG padding')
        else:
            require(kind == b'IDAT' and length > 0, 'image', 'Unexpected embedded launcher PNG chunk')
            idats += 1
        cursor = end
    require(idats > 0, 'image', 'The embedded launcher PNG has no data')
    width, height, rgba = decode_png_rgba(raw)
    require((width, height) == (256, 256) and sha(rgba[3::4]) == PNG_ALPHA,
            'geometry', 'Retain the native launcher PNG geometry and alpha')
    return rgba


def preserved_ranges(raw):
    require(len(raw) == SIZE, 'edition', 'Select the exact Steam launcher byte size')
    check = sha256()
    ranges = []
    last = 0
    for start, end in MUTABLE:
        ranges.append((last, last, start-last))
        check.update(raw[last:start])
        last = end
    ranges.append((last, last, SIZE-last))
    check.update(raw[last:])
    require(check.hexdigest() == IMMUTABLE, 'edition', 'Launcher bytes outside the three editable icon regions changed')
    png_pixels(raw[PNG_AT:PNG_AT+PNG_SIZE])
    return ranges


def render_png(stock, rgba):
    for level in (9, 8, 7, 6, 5):
        native = BytesIO()
        with Image.frombytes('RGBA', (256, 256), rgba) as image:
            image.save(native, 'PNG', compress_level=level)
        encoded = native.getvalue()
        _, _, _, chunks = png_info(encoded)
        idat = b''.join(encoded[start:end] for kind, start, end in chunks if kind == b'IDAT')
        gap = PNG_SIZE - PNG_HEAD_SIZE - len(idat) - len(PNG_TAIL)
        if gap < 0 or 0 < gap < 12:
            continue
        pad = b''
        if gap:
            payload = bytes(gap-12)
            pad = pack('>I', len(payload)) + PAD + payload + pack('>I', crc32(PAD+payload))
        result = stock[:PNG_HEAD_SIZE] + idat + pad + PNG_TAIL
        require(png_pixels(result) == rgba, 'verify', 'The fixed launcher PNG does not match the edited pixels')
        return result
    raise GameAssetError('limit', 'The edited PNG does not fit the original launcher resource')


class EphemeralIconPng:
    codec_id = f'{PROVIDER}:fixed-clear-gld3-png'
    api_version = 1
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and dict(config) == PNG_CONFIG, 'config', 'Choose the exact clear GLD3 launcher icon')

    def decode(self, raw, config):
        self.validate_config(config)
        rgba = png_pixels(raw)
        frame = ImageFrame('frame', encode_rgba_png(256, 256, rgba), 256, 256)
        return ImageDocument(self.codec_id, raw, (frame,), rgba)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and self.decode(document.raw, config) == document
                and isinstance(replacements, Mapping) and not set(replacements)-{'frame'}, 'snapshot', 'The launcher icon snapshot changed')
        if 'frame' not in replacements:
            return document.raw
        width, height, rgba = decode_png_rgba(replacements['frame'])
        require((width, height) == (256, 256) and sha(rgba[3::4]) == PNG_ALPHA,
                'geometry', 'Retain the native launcher PNG geometry and alpha')
        return document.raw if rgba == document.state else render_png(document.raw, rgba)


class EphemeralShell(PEPictureArchive):
    codec_id = f'{PROVIDER}:stock-pe-icons'

    def inspect(self, source, config):
        raw = read_all(source)
        preserved_ranges(raw)
        index = super().inspect(BytesIO(raw), config)
        require(tuple((member.name, member.state) for member in index.members) == SLOT_MEMBERS,
                'edition', 'The expected launcher icon component roster changed')
        return index

    def rebuild(self, source, index, replacements, output, config):
        raw = read_all(source)
        require(len(raw) == SIZE and sha(raw) == STOCK, 'edition', 'Choose the unmodified stock launcher to rebuild')
        require(output.tell() == 0, 'stream', 'The launcher output must be empty')
        result = BytesIO()
        super().rebuild(BytesIO(raw), index, replacements, result, config)
        candidate = bytearray(result.getvalue())
        field = index.state.checksum_field
        candidate[field:field+4] = raw[field:field+4]
        revised = bytes(candidate)
        self.inspect(BytesIO(revised), config)
        output.write(revised)


def setup(context):
    context.register_archive_codec(EphemeralShell())
    context.register_image_codec(EphemeralIconPng())
