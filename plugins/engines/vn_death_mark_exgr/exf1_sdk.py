# SPDX-License-Identifier: GPL-3.0-only
"""Private SDK projection of explicitly selected stock EXF1 glyph masks."""

from hashlib import sha256

from .death_mark1_exgr_zip import aliases, emit, read
from scriptneko.sdk import (
    ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame,
    decode_png_rgba, encode_rgba_png,
)

from .native_exf1 import GLYPH, MAX_FONT, exact_glyph, read as read_font

ARCHIVE_ID = 'vn_death_mark_exgr:exf1-selected-alpha'
IMAGE_ID = 'vn_death_mark_exgr:exf1-mask'
VERSION = '1.0.0'
ARCHIVE_VARIANT = 'death-mark-exf1-selected-alpha-v1'
IMAGE_CONFIG = {'variant': 'death-mark-exf1-mask-v1'}
FONT_LAYOUTS = {
    'fontdata_fontdata01.exp': '7398c2fa3e63010781e83d7a93a14c2d3b20ff54d5276f24bc172fc28ee714ef',
    'fontdata_fontdata01_en.exp': 'b568a76047072509d17fb5ea670bd95a879627c6c2ae0c0e79592f55648f0855',
    'fontdata_fontdata02.exp': '078efa32b2385a28600aa11b7e337125d8af9afb9675e611b7f57592d7c5628e',
    'fontdata_fontdata02_en.exp': 'e750ae475dccf72b788662ca5e4b1f55884b83562b72a94e1a6842d11e5d3162',
}
APPROVED_MAP = {0x41: 0x41, 0x82a0: 0x3042, 0x8e9a: 0x5b57}


def layout_pin(raw, font):
    digest = sha256()
    previous = 0
    for glyph in font.entries.values():
        digest.update(raw[previous:glyph.begin])
        previous = glyph.end
    digest.update(raw[previous:])
    return digest.hexdigest()


class Exf1SelectedAlpha:
    api_version = 1
    codec_id = ARCHIVE_ID
    version = VERSION
    can_write = True

    @staticmethod
    def validate_config(config):
        if set(config) != {'variant', 'layout_sha256', 'codes'} or config['variant'] != ARCHIVE_VARIANT:
            raise GameAssetError('config', 'Select the exact Death Mark EXF1 glyph mask variant')
        codes = config['codes']
        if (config['layout_sha256'] not in FONT_LAYOUTS.values()
                or type(codes) not in (list, tuple)
                or not 1 <= len(codes) <= len(APPROVED_MAP)
                or any(type(code) is not int or code not in APPROVED_MAP for code in codes)
                or len(set(codes)) != len(codes)):
            raise GameAssetError('config', 'Select distinct verified nonzero Death Mark glyph codes')

    def _open(self, raw, config):
        self.validate_config(config)
        try:
            font = read_font(raw)
            if layout_pin(raw, font) != config['layout_sha256']:
                raise ValueError('EXF1 header, metrics, or pointer table changed')
            spans = {}
            for code in sorted(config['codes']):
                glyph = exact_glyph(font, code)
                spans[f'glyph-{code:04x}'] = (glyph.begin - GLYPH.size, glyph.end)
        except ValueError as error:
            raise GameAssetError('variant', str(error)) from error
        members = tuple(ArchiveMember(key, key + '.exfalpha', end - start)
                        for key, (start, end) in spans.items())
        return ArchiveIndex(ARCHIVE_ID, members, (sha256(raw).digest(), tuple(spans.items())))

    def inspect(self, source, config):
        return self._open(read(source, MAX_FONT), config)

    def _checked(self, source, index, config):
        raw = read(source, MAX_FONT)
        current = self._open(raw, config)
        if type(index) is not ArchiveIndex or current != index or current.state != index.state:
            raise GameAssetError('snapshot', 'Death Mark EXF1 source changed since inspection')
        return raw, dict(current.state[1])

    def read_member(self, source, index, key, output, config):
        if aliases(source, output):
            raise GameAssetError('stream', 'Glyph read requires an independent output stream')
        raw, spans = self._checked(source, index, config)
        index.member(key)
        start, end = spans[key]
        emit(output, raw[start:end])

    def rebuild(self, source, index, replacements, output, config):
        if aliases(source, output):
            raise GameAssetError('stream', 'EXF1 rebuild requires an independent output stream')
        raw, spans = self._checked(source, index, config)
        result = bytearray(raw)
        for key, stream in replacements.items():
            index.member(key)
            if aliases(source, stream) or aliases(output, stream):
                raise GameAssetError('stream', 'EXF1 rebuild requires independent replacement streams')
            start, end = spans[key]
            patch = read(stream, end - start)
            if len(patch) != end - start or patch[:GLYPH.size] != raw[start:start + GLYPH.size]:
                raise GameAssetError('image', 'EXF1 replacement must retain the original metrics and size')
            result[start:end] = patch
        rebuilt = bytes(result)
        if self._open(rebuilt, config) != index or read(source, MAX_FONT) != raw:
            raise GameAssetError('snapshot', 'EXF1 source or glyph descriptors changed')
        emit(output, rebuilt)


def _dimensions(raw):
    if type(raw) is not bytes or not GLYPH.size < len(raw) <= GLYPH.size + 48**2:
        raise GameAssetError('image', 'EXF1 glyph mask body exceeds its native bounds')
    length, width, height, _, _ = GLYPH.unpack_from(raw)
    if not 1 <= width <= 48 or not 1 <= height <= 48 or length != width * height or length + GLYPH.size != len(raw):
        raise GameAssetError('image', 'EXF1 glyph mask geometry and alpha extent must agree')
    return width, height


class Exf1Mask:
    api_version = 1
    codec_id = IMAGE_ID
    version = VERSION
    can_write = True

    @staticmethod
    def validate_config(config):
        if dict(config) != IMAGE_CONFIG:
            raise GameAssetError('config', 'Select the exact Death Mark EXF1 glyph mask')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height = _dimensions(raw)
        rgba = bytearray(b'\xff' * (4 * width * height))
        rgba[3::4] = raw[GLYPH.size:]
        frame = ImageFrame('mask', encode_rgba_png(width, height, bytes(rgba)), width, height)
        return ImageDocument(IMAGE_ID, raw, (frame,), sha256(raw).digest())

    def encode(self, document, replacements, config):
        self.validate_config(config)
        raw = document.raw
        width, height = _dimensions(raw)
        if document.codec_id != IMAGE_ID or document.state != sha256(raw).digest():
            raise GameAssetError('snapshot', 'Death Mark glyph mask changed since inspection')
        if not replacements:
            return raw
        if set(replacements) != {'mask'}:
            raise GameAssetError('image', 'Select the glyph mask frame')
        new_width, new_height, pixels = decode_png_rgba(replacements['mask'])
        mask = b'\xff' * (width * height)
        if (new_width, new_height) != (width, height) or any(pixels[channel::4] != mask for channel in range(3)):
            raise GameAssetError('image', 'Keep the EXF1 glyph canvas fixed and change only alpha')
        return raw[:GLYPH.size] + pixels[3::4]
