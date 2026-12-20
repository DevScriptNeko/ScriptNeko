# SPDX-License-Identifier: GPL-3.0-only
"""Fixed-length RGB edits for PE RT_ICON and RT_CURSOR 32-bit DIB components."""
from collections.abc import Mapping
from dataclasses import dataclass
import struct

from scriptneko.sdk import ImageDocument, ImageFrame, GameAssetError, encode_rgba_png, decode_png_rgba

VARIANT = 'pe-rt-icon-cursor-32bpp-dib-v1'

@dataclass(frozen=True)
class State:
    raw: bytes
    pixels: bytes
    start: int
    end: int
    frame: ImageFrame

class PEIconCursorDIB:
    api_version = 1
    codec_id = 'vn_nknoevl_extra:pe-dib'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Expected PE32 RT_ICON/RT_CURSOR DIB variant')

    def decode(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) < 100:
            raise GameAssetError('variant', 'PE image resource is truncated')
        start = 4 if raw[:4] == b'\0\0\0\0' else 0
        if start == 4 and len(raw) < 44:
            raise GameAssetError('variant', 'PE cursor hotspot is truncated')
        header, width, double_height, planes, bpp, compression, _ = struct.unpack_from('<IiiHHII', raw, start)
        if (header != 40 or not 1 <= width <= 256 or double_height != width * 2
                or planes != 1 or bpp != 32 or compression != 0):
            raise GameAssetError('variant', 'Expected square uncompressed 32-bit DIB with AND mask')
        pixel_start = start + header
        pixel_end = pixel_start + width * width * 4
        mask_bytes = ((width + 31) // 32) * 4 * width
        if len(raw) != pixel_end + mask_bytes:
            raise GameAssetError('geometry', 'PE image resource length or mask differs')
        pixels = bytearray(width * width * 4)
        for y in range(width):
            row = pixel_start + (width - 1 - y) * width * 4
            for x in range(width):
                dst = (y * width + x) * 4
                blue, green, red, alpha = raw[row + x * 4:row + x * 4 + 4]
                pixels[dst:dst + 4] = (red, green, blue, alpha)
        pixels = bytes(pixels)
        frame = ImageFrame('frame', encode_rgba_png(width, width, pixels), width, width)
        return ImageDocument(self.codec_id, raw, (frame,), State(raw, pixels, pixel_start, pixel_end, frame))

    def encode(self, document, replacements, config):
        self.validate_config(config)
        if (type(document) is not ImageDocument or document.codec_id != self.codec_id
                or type(document.state) is not State or not isinstance(replacements, Mapping)):
            raise GameAssetError('contract', 'Expected original PE image snapshot')
        original = self.decode(document.raw, config)
        if document != original or set(replacements) - {'frame'}:
            raise GameAssetError('snapshot', 'PE image snapshot or frame key differs')
        selected = replacements.get('frame')
        if selected is None or selected == original.frames[0].png:
            return original.raw
        width, height, pixels = decode_png_rgba(selected)
        if (width, height) != (original.frames[0].width, original.frames[0].height):
            raise GameAssetError('geometry', 'PE image geometry must remain fixed')
        if any(pixels[i + 3] != original.state.pixels[i + 3] for i in range(0, len(pixels), 4)):
            raise GameAssetError('alpha', 'PE image alpha/AND mask relationship must stay fixed')
        output = bytearray(original.raw)
        for y in range(width):
            row = original.state.start + (height - 1 - y) * width * 4
            for x in range(width):
                src = (y * width + x) * 4
                red, green, blue, alpha = pixels[src:src + 4]
                output[row + x * 4:row + x * 4 + 4] = (blue, green, red, alpha)
        output = bytes(output)
        fresh = self.decode(output, config)
        if (fresh.state.pixels != pixels or output[:original.state.start] != original.raw[:original.state.start]
                or output[original.state.end:] != original.raw[original.state.end:]):
            raise GameAssetError('verify', 'Fresh PE DIB pixels or metadata differ')
        return output
