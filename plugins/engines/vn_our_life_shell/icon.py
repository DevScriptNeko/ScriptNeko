# SPDX-License-Identifier: GPL-3.0-only
"""Edit only the RGB planes of the exact Our Life launcher icon resources."""

from collections.abc import Mapping
from hashlib import sha256
from struct import Struct, iter_unpack, pack_into, unpack_from

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png


PROVIDER = 'vn_our_life_shell'
WINDOWS = {
    'OurLife.exe': (23552, 19104, 'abaefb19777e5216e04924e3760dc8caf1cfaeb1d0f77434e35f8d9be97533b9'),
    'OurLife-32.exe': (20480, 16032, '764717c70cb923c056e873c853086f592b2489f7eaf0eba470d454a414001235'),
}
ICNS = 'OurLife.app/Contents/Resources/icon.icns'
ICNS_CARRIERS = (ICNS, 'game/icon.icns')
MAC_MASK = '5f4ecdb7b71c3e403983fe405cddcdc2f2576b655fdb3e80d94a6f7c32e58bc2'
CHECKSUM = 216
SIDE = 32
PIXELS = SIDE**2
PIXEL_BYTES = PIXELS * 4
ICNS_HEADER = Struct('>4sI')
FRAME = '32x32'


def require(condition, code, message):
    if not condition:
        raise GameAssetError(code, message)


def windows_checksum(raw):
    total = sum(word for word, in iter_unpack('<H', raw[:CHECKSUM] + raw[CHECKSUM+4:]))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return total + len(raw)


def windows_base(raw, name):
    size, offset, pin = WINDOWS[name]
    require(len(raw) == size and raw[:2] == b'MZ', 'format', 'Unexpected Our Life launcher extent')
    start = offset + 40
    masked = bytearray(raw)
    masked[CHECKSUM:CHECKSUM+4] = bytes(4)
    for channel in range(3):
        masked[start + channel:start + PIXEL_BYTES:4] = bytes(PIXELS)
    require(sha256(masked).hexdigest() == pin
            and unpack_from('<I', raw, CHECKSUM)[0] == windows_checksum(raw),
            'variant', 'Launcher bytes outside the icon RGB planes differ from the qualified edition')
    return start


def windows_pixels(raw, start):
    output = bytearray(PIXEL_BYTES)
    for y in range(SIDE):
        for x in range(SIDE):
            source = start + ((SIDE - 1 - y) * SIDE + x) * 4
            target = (y * SIDE + x) * 4
            b, g, r, a = raw[source:source+4]
            output[target:target+4] = bytes((r, g, b, a))
    return bytes(output)


def windows_write(raw, name, pixels):
    start = windows_base(raw, name)
    output = bytearray(raw)
    for y in range(SIDE):
        for x in range(SIDE):
            target = start + ((SIDE - 1 - y) * SIDE + x) * 4
            source = (y * SIDE + x) * 4
            r, g, b = pixels[source:source+3]
            output[target:target+3] = bytes((b, g, r))
    pack_into('<I', output, CHECKSUM, windows_checksum(output))
    return bytes(output)


def rle_planes(raw):
    cursor = 0
    for _ in range(3):
        output = bytearray()
        while len(output) < PIXELS:
            require(cursor < len(raw), 'format', 'Truncated ICNS RGB command')
            flag = raw[cursor]
            cursor += 1
            repeat = flag >= 128
            length = flag - 125 if repeat else flag + 1
            size = 1 if repeat else length
            require(cursor + size <= len(raw) and len(output) + length <= PIXELS,
                    'format', 'ICNS command exceeds its channel or native chunk')
            chunk = raw[cursor:cursor+size]
            output.extend(chunk * length if repeat else chunk)
            cursor += size
        yield bytes(output)
    require(cursor == len(raw), 'format', 'Unexpected bytes after ICNS RGB planes')


def icns_pixels(raw):
    require(32 <= len(raw) <= 8192 and ICNS_HEADER.unpack_from(raw) == (b'icns', len(raw)),
            'format', 'Invalid bounded Our Life ICNS header')
    tag, length = ICNS_HEADER.unpack_from(raw, 8)
    split = 8 + length
    require(tag == b'il32' and 8 < length and split + 8 + PIXELS == len(raw)
            and ICNS_HEADER.unpack_from(raw, split) == (b'l8mk', PIXELS + 8),
            'format', 'Expected one il32 bitmap and one 32-pixel alpha chunk')
    mask_chunk = raw[split:]
    alpha = mask_chunk[8:]
    require(sha256(alpha).hexdigest() == MAC_MASK, 'variant', 'Unexpected Our Life ICNS alpha map')
    red, green, blue = rle_planes(raw[16:split])
    return bytes(channel for pixel in zip(red, green, blue, alpha, strict=True) for channel in pixel), mask_chunk


def icns_write(mask_chunk, pixels):
    color = bytearray()
    for channel in range(3):
        plane = pixels[channel::4]
        for start in range(0, len(plane), 128):
            literal = plane[start:start+128]
            color.append(len(literal) - 1)
            color.extend(literal)
    payload = ICNS_HEADER.pack(b'il32', 8 + len(color)) + color + mask_chunk
    return ICNS_HEADER.pack(b'icns', 8 + len(payload)) + payload


class OurLifeLauncherIcon:
    api_version = 1
    codec_id = PROVIDER + ':launcher-icon'
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    def validate_config(self, config):
        require(isinstance(config, Mapping) and set(config) == {'carrier'} and type(config['carrier']) is str
                and config['carrier'] in (*WINDOWS, *ICNS_CARRIERS), 'config', 'Select a qualified Our Life icon carrier')

    def decode(self, raw, config):
        self.validate_config(config)
        name = config['carrier']
        require(type(raw) is bytes, 'format', 'Expected raw icon carrier bytes')
        pixels = icns_pixels(raw)[0] if name in ICNS_CARRIERS else windows_pixels(raw, windows_base(raw, name))
        return ImageDocument(self.codec_id, raw,
                             (ImageFrame(FRAME, encode_rgba_png(SIDE, SIDE, pixels), SIDE, SIDE),))

    def encode(self, document, replacements, config):
        require(type(document) is ImageDocument and isinstance(replacements, Mapping)
                and (not replacements or set(replacements) == {FRAME}),
                'contract', 'Expected the original document and its single icon frame')
        fresh = self.decode(document.raw, config)
        require(fresh == document, 'snapshot', 'Original icon document changed')
        if not replacements:
            return document.raw
        png = replacements[FRAME]
        require(type(png) is bytes and 24 <= len(png) <= 64 * 1024 and png[12:16] == b'IHDR'
                and unpack_from('>II', png, 16) == (SIDE, SIDE),
                'geometry', 'Icon edits must retain a bounded 32 by 32 PNG canvas')
        width, height, target = decode_png_rgba(png)
        baseline = decode_png_rgba(fresh.frames[0].png)[2]
        require((width, height) == (SIDE, SIDE) and target[3::4] == baseline[3::4],
                'nonrepresentable', 'Launcher icon edits must preserve the original alpha map')
        if target == baseline:
            return document.raw
        name = config['carrier']
        result = (icns_write(icns_pixels(document.raw)[1], target) if name in ICNS_CARRIERS
                  else windows_write(document.raw, name, target))
        require(decode_png_rgba(self.decode(result, config).frames[0].png)[2] == target,
                'verify', 'Edited icon pixels differ on fresh native read')
        return result
