# SPDX-License-Identifier: GPL-3.0-only
"""Expose the eight fixed opaque RGB icons in the exact Eliza Steam launcher."""

from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


OWNER = 'profile_eliza_windows_shell'
ENGINE = 'vn_eliza_windows_shell'
ARCHIVE = f'{ENGINE}:pe64-launcher-icon-archive'
IMAGE = f'{ENGINE}:opaque-dib24'
PROFILE = f'{OWNER}:windows-steam-716500-stock-icons', '1.0.0'
TITLE = 'Eliza.exe'
GROUP_ID, LANGUAGE = 32512, 0
EXE_SIZE = 1692160
STOCK = '461051c8e8d1c52ec56caae16e2aa21ba45fb9e71a3b2b1fa79372592cd81793'
PROTECTED = '30f204ab70dd2a2793a9d811030436f855fe55337fd729b6b6b7608899b96c18'
LAYOUT = (
    (1, 24, 1376896, 1864), (2, 32, 1378760, 3240), (3, 48, 1382000, 7336), (4, 64, 1389336, 12840),
    (5, 96, 1402176, 28840), (6, 128, 1431016, 51240), (7, 256, 1482256, 204840), (8, 16, 1687096, 872),
)
ARCHIVE_CONFIG = {'variant': 'eliza-exact-pe64-dib24-icons-v1'}
IMAGE_CONFIG = {'variant': 'eliza-opaque-square-dib24-v1'}
RGB = {width for _, width, _, _ in LAYOUT}
HEADER = 40


def sha(raw):
    return sha256(raw).hexdigest()


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code, message)


def mutable_pixels():
    return tuple((start + HEADER, 3 * side * side) for _, side, start, _ in LAYOUT)


def validate_protected(raw):
    require(len(raw) == EXE_SIZE, 'edition', 'Select the original Eliza Windows launcher extent')
    immutable = bytearray(raw)
    for start, count in mutable_pixels():
        immutable[start:start+count] = bytes(count)
    require(sha(immutable) == PROTECTED, 'edition', 'Only the verified stock launcher RGB planes can be edited')


def read_at(stream, offset, limit):
    position = stream.tell()
    try:
        stream.seek(offset)
        return stream.read(limit)
    finally:
        stream.seek(position)


class ElizaDib24:
    api_version, version, codec_id, can_write = 1, '1.0.0', IMAGE, True

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and dict(config) == IMAGE_CONFIG,
                'config', 'Select the verified fixed Eliza launcher DIB format')

    def decode(self, raw, config):
        self.validate_config(config)
        require(type(raw) is bytes and len(raw) >= HEADER, 'image', 'Launcher DIB header is truncated')
        header, width, height, planes, depth, compression, size, *rest = unpack_from('<IiiHHIIiiII', raw)
        require(width in RGB and (header, height, planes, depth, compression, size, rest) == (
            HEADER, 2 * width, 1, 24, 0, len(raw)-HEADER, [0, 0, 0, 0]),
            'image', 'Expected the exact opaque Eliza DIB layout')
        row_bytes = width * 3
        rgb_end = HEADER + row_bytes * width
        mask_bytes = ((width + 31) // 32) * 4 * width
        require(len(raw) == rgb_end + mask_bytes and raw[rgb_end:] == bytes(mask_bytes),
                'image', 'The launcher DIB mask or storage extent changed')
        pixels = bytearray(b'\xff') * (width * width * 4)
        for row in range(width):
            before = HEADER + (width - row - 1) * row_bytes
            after = row * width * 4
            stop = after + width * 4
            bgr = raw[before:before+row_bytes]
            pixels[after:stop:4] = bgr[2::3]
            pixels[after+1:stop:4] = bgr[1::3]
            pixels[after+2:stop:4] = bgr[0::3]
        result = bytes(pixels)
        frame = ImageFrame('frame', encode_rgba_png(width, width, result), width, width)
        return ImageDocument(self.codec_id, raw, (frame,), result)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        require(type(document) is ImageDocument and document.codec_id == self.codec_id and isinstance(replacements, Mapping),
                'contract', 'Pass the original DIB document and a replacement frame')
        stock = self.decode(document.raw, config)
        require(document == stock and document.state == stock.state and replacements.keys() <= {'frame'},
                'snapshot', 'Launcher icon projection differs')
        frame, = stock.frames
        if 'frame' not in replacements or replacements['frame'] == frame.png:
            return stock.raw
        width, height, pixels = decode_png_rgba(replacements['frame'])
        require((width, height) == (frame.width, frame.height), 'geometry', 'Launcher icon dimensions must remain fixed')
        require(pixels[3::4] == b'\xff' * (width * height), 'alpha', 'The launcher icon must remain fully opaque')
        rendered = bytearray(stock.raw)
        for row in range(height):
            start = HEADER + (height - row - 1) * width * 3
            end = start + width * 3
            rgba = pixels[row*width*4:(row+1)*width*4]
            rendered[start:end:3] = rgba[2::4]
            rendered[start+1:end:3] = rgba[1::4]
            rendered[start+2:end:3] = rgba[0::4]
        result = bytes(rendered)
        require(self.decode(result, config).state == pixels, 'integrity', 'Launcher icon RGB failed fresh readback')
        return result


class ElizaShellIcons:
    api_version, version, codec_id, can_write = 1, '1.0.0', ARCHIVE, True

    @staticmethod
    def validate_config(config):
        require(isinstance(config, Mapping) and dict(config) == ARCHIVE_CONFIG,
                'config', 'Select the exact Steam Eliza launcher icon recipe')

    def index(self, raw):
        validate_protected(raw)
        members = tuple(ArchiveMember(f'icon-{key}', f'ICON/{key}/{LANGUAGE}', size, (start, size))
                        for key, _, start, size in LAYOUT)
        return ArchiveIndex(self.codec_id, members, sha(raw))

    def inspect(self, source, config):
        self.validate_config(config)
        return self.index(read_at(source, 0, EXE_SIZE+1))

    def captured(self, source, index, config):
        self.validate_config(config)
        raw = read_at(source, 0, EXE_SIZE+1)
        fresh = self.index(raw)
        require(type(index) is ArchiveIndex and index == fresh and index.state == fresh.state,
                'snapshot', 'Exact launcher snapshot differs')
        return raw, fresh

    def read_member(self, source, index, key, output, config):
        require(source is not output and output.tell() == 0, 'stream', 'Open a separate empty icon output stream')
        raw, fresh = self.captured(source, index, config)
        start, size = fresh.member(key).state
        require(output.write(raw[start:start+size]) == size, 'stream', 'Launcher icon output was incomplete')

    def rebuild(self, source, index, replacements, output, config):
        require(source is not output and output.tell() == 0 and isinstance(replacements, Mapping),
                'stream', 'Pass independent icon inputs and a new launcher output')
        raw, fresh = self.captured(source, index, config)
        result = bytearray(raw)
        for key, payload in replacements.items():
            require(payload is not source and payload is not output, 'stream', 'Replacement aliases a launcher stream')
            start, size = fresh.member(key).state
            value = read_at(payload, 0, size+1)
            require(len(value) == size, 'geometry', 'Launcher icon replacement extent changed')
            result[start:start+size] = value
        validate_protected(result)
        require(output.write(result) == len(result), 'stream', 'Launcher output was incomplete')


def setup(context):
    context.register_archive_codec(ElizaShellIcons())
    context.register_image_codec(ElizaDib24())
