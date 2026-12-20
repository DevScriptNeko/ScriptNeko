# SPDX-License-Identifier: GPL-3.0-only
"""Bound the exact Birth launcher icon RGB windows without modifying PE security metadata."""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO

from plugins.vn_gamemaker_txtr.prefix_image import FixedPrefixPNG, VARIANT as PNG_VARIANT
from plugins.vn_gamemaker_txtr.prefix_wire import png_info
from plugins.vn_nknoevl_extra.pe_dib import PEIconCursorDIB, VARIANT as DIB_VARIANT
from plugins.vn_nknoevl_extra.pe_resources import PEPictureArchive, State
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, decode_png_rgba


ARCHIVE = 'vn_birth_title_icons:exact-windows-icon-archive'
DIB = 'vn_birth_title_icons:fixed-icon-dib-rgb'
PNG = 'vn_birth_title_icons:fixed-icon-png-rgb'
PROFILE = ('profile_birth_title_icons:windows-steam-1249260-launcher-icons', '1.0.0')
CONFIG = {'variant': 'birth-1249260-exact-windows-launcher-icons-v1'}
CARRIER = 'Birth ME Code.exe'
STOCK = 'a9ec3a429a72e3264559c32bc97f73a63f74c683367cb8ce80f75b56ab6bffff'
SIZE, CHECKSUM, CODE_START, CODE_LENGTH = 4983296, 384, 1024, 3219456
NORMALIZED = 'b7a0bcbea02ffe9c1e2a3780acaa26b1518b8d7514ca873cd011a13c75ce886d'
PNG_ALPHA = '4558a457b626ee63847663a9d50ede9c9527e2ebaa7830e32bb472256eb073c2'
FROZEN_START, FROZEN_STOP = 0x4AEC00, 0x4B0980
ICON_DIBS = ((0x4A3F7C, 1128, 16), (0x4A43E4, 4264, 32), (0x4A548C, 9640, 48),
             (0x4A7A34, 16936, 64), (0x4ABC5C, 67624, 128))
PNG_START, PNG_SIZE = 0x4BC484, 13501
MEMBERS = tuple((f'ICON/{i}/2057', start, size, 3) for i, (start, size, _) in
                enumerate((*ICON_DIBS, (PNG_START, PNG_SIZE, 256)), 1))


def fail(code, message):
    raise GameAssetError(code, message)


def rgb_spans():
    result = []
    for offset, _, width in ICON_DIBS:
        start, stop = offset + 40, offset + 40 + width * width * 4
        if width == 128:
            result.extend(((start, FROZEN_START), (FROZEN_STOP, stop)))
        else:
            result.append((start, stop))
    return tuple(result)


def writable_ranges():
    return ((CHECKSUM, 4), *((start, stop - start) for start, stop in rgb_spans()), (PNG_START, PNG_SIZE))


def png_pixels(raw):
    width, height, _, chunks = png_info(raw, lambda: None)
    if len(raw) != PNG_SIZE or (width, height) != (256, 256):
        fail('geometry', 'Keep the original Birth 256-pixel shell icon slot')
    if tuple(kind for kind, _, _ in chunks if kind not in (b'IDAT', b'snPD')) != (b'IHDR', b'IEND'):
        fail('metadata', 'The Birth shell icon contains an unqualified PNG metadata chunk')
    _, _, rgba = decode_png_rgba(raw)
    if sha256(rgba[3::4]).hexdigest() != PNG_ALPHA:
        fail('alpha', 'Keep the original Birth shell icon opacity')
    return rgba


class BirthTitleIcons(PEPictureArchive):
    codec_id = ARCHIVE

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            fail('config', 'Select the exact Birth Windows title-icon edition')

    def parse(self, data):
        if type(data) is not bytes or len(data) != SIZE:
            fail('variant', 'Expected the exact Birth Windows launcher layout')
        normalized = bytearray(data)
        normalized[CHECKSUM:CHECKSUM+4] = bytes(4)
        for start, stop in rgb_spans():
            cleared = bytes((stop-start)//4)
            for channel in range(3):
                normalized[start+channel:stop:4] = cleared
        normalized[PNG_START:PNG_START+PNG_SIZE] = bytes(PNG_SIZE)
        if sha256(normalized).hexdigest() != NORMALIZED:
            fail('variant', 'The launcher changed outside its qualified icon RGB windows')
        png_pixels(data[PNG_START:PNG_START+PNG_SIZE])
        return State(sha256(data).digest(), SIZE, CHECKSUM, CODE_START, CODE_LENGTH, MEMBERS)

    def inspect(self, source, config):
        self.validate_config(config)
        state = self.parse(self.stock_bytes(source))
        members = tuple(ArchiveMember(f'member-{n:06d}', name, length, (start, length))
                        for n, (name, start, length, _) in enumerate(MEMBERS))
        return ArchiveIndex(self.codec_id, members, state)

    @staticmethod
    def stock_bytes(source):
        at = source.tell()
        try:
            source.seek(0)
            return source.read(SIZE + 1)
        finally:
            source.seek(at)

    def _verified(self, source, index, config):
        self.validate_config(config)
        data = self.stock_bytes(source)
        if type(index) is not ArchiveIndex or index.codec_id != ARCHIVE or self.parse(data) != index.state:
            fail('snapshot', 'Birth launcher or icon index changed')
        return data

    def rebuild(self, source, index, replacements, output, config):
        data = self._verified(source, index, config)
        if not isinstance(replacements, Mapping) or output.tell() != 0:
            fail('contract', 'Birth icon textures require independent empty output and member streams')
        changed = {}
        for key, stream in replacements.items():
            _, start, size, _ = MEMBERS[self._ordinal(index, key)]
            at = stream.tell()
            try:
                stream.seek(0)
                payload = stream.read(size + 1)
            finally:
                stream.seek(at)
            if len(payload) != size:
                fail('geometry', 'Keep the exact Birth icon resource length')
            if payload != data[start:start+size]:
                changed[key] = BytesIO(payload)
        if not changed:
            output.write(data)
            return
        super().rebuild(source, index, changed, output, config)


class BirthTitleDib(PEIconCursorDIB):
    codec_id = DIB

    def encode(self, document, replacements, config):
        rebuilt = super().encode(document, replacements, config)
        if len(rebuilt) == ICON_DIBS[-1][1]:
            origin = ICON_DIBS[-1][0]
            if rebuilt[FROZEN_START-origin:FROZEN_STOP-origin] != document.raw[FROZEN_START-origin:FROZEN_STOP-origin]:
                fail('protected', 'The 128-pixel icon has a protected native byte range')
        return rebuilt


class BirthTitlePng(FixedPrefixPNG):
    codec_id = PNG

    def decode(self, raw, config):
        png_pixels(raw)
        return super().decode(raw, config)

    def encode(self, document, replacements, config):
        rebuilt = super().encode(document, replacements, config)
        png_pixels(rebuilt)
        return rebuilt
