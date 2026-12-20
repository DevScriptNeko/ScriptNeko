# SPDX-License-Identifier: GPL-3.0-only
"""Indexed 1280 x 720 BI_RGB. Two trailing zeroes are counted by the source."""
from dataclasses import replace
import struct
from scriptneko.sdk import RasterImageCodec, ImageDocument, GameAssetError


def verify(ok):
    if not ok:
        raise GameAssetError('bmp_layout', 'Expected the original Steam Prison palette and terminated 8-bit bitmap')


def view(raw):
    verify(type(raw) is bytes and 54 < len(raw) <= 922680 and raw[:2] == b'BM' and raw[-2:] == b'\0\0')
    total, reserved, offset = struct.unpack_from('<III', raw, 2)
    header = struct.unpack_from('<IiiHHII', raw, 14)
    used = struct.unpack_from('<I', raw, 46)[0] or 256
    verify(1 <= used <= 256 and offset == 54 + used * 4 and reserved == 0 and
           total == len(raw) == offset + 921602 and header == (40, 1280, 720, 1, 8, 0, 921602))
    return raw[:34] + struct.pack('<I', 921600) + raw[38:]


class Bitmap(RasterImageCodec):
    def __init__(self):
        super().__init__('vn_prison:bitmap')

    def validate_config(self, config):
        super().validate_config(config)
        verify(config['format'] == 'bmp')

    def decode(self, raw, config):
        self.validate_config(config)
        doc = super().decode(view(raw), config)
        return replace(doc, raw=raw)

    def encode(self, document, replacements, config):
        self.validate_config(config)
        verify(type(document) is ImageDocument)
        normal = view(document.raw)
        rebuilt = super().encode(replace(document, raw=normal), replacements, config)
        offset = struct.unpack_from('<I', normal, 10)[0]
        verify(len(rebuilt) == len(normal) and rebuilt[:offset] == normal[:offset] and rebuilt[-2:] == normal[-2:])
        return document.raw[:offset] + rebuilt[offset:]
