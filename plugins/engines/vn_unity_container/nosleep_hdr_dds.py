# SPDX-License-Identifier: GPL-3.0-only
"""Bounded lossless DDS exchange for native No Sleep HDR Texture2D mip chains."""
from dataclasses import dataclass
import struct

# DDS_HEADER plus DDS_HEADER_DXT10, expressed as native little-endian words.
# https://learn.microsoft.com/en-us/windows/win32/direct3ddds/dds-file-layout-for-textures
DDS_HEADER_SIZE = 148
BC6H_UF16 = 95
RGBA_HALF = 10
TEXTURE_2D = 3
FOURCC = int.from_bytes(b'DX10', 'little')
REQUIRED = 0x1007
LINEAR_SIZE = 0x80000
PITCH = 0x8
MIP_COUNT = 0x20000
DEPTH = 0x800000
TEXTURE_CAPS = 0x1000
MIP_CAPS = 0x400008


@dataclass(frozen=True)
class NativeLayout:
    width: int
    height: int
    mip_count: int
    dxgi_format: int

    @property
    def spans(self):
        if (not 1 <= max(self.width, self.height) <= 4096
                or min(self.width, self.height) < 1
                or not 1 <= self.mip_count <= max(self.width, self.height).bit_length()
                or self.dxgi_format not in (BC6H_UF16, RGBA_HALF)):
            raise ValueError('Unsupported native HDR Texture2D dimensions, mip count or format')
        sizes = ((max(1, self.width >> level), max(1, self.height >> level))
                 for level in range(self.mip_count))
        if self.dxgi_format == BC6H_UF16:
            return tuple(((width + 3) // 4) * ((height + 3) // 4) * 16 for width, height in sizes)
        return tuple(width * height * 8 for width, height in sizes)

    @property
    def flags(self):
        size_flag = LINEAR_SIZE if self.dxgi_format == BC6H_UF16 else PITCH
        return REQUIRED | size_flag | (MIP_COUNT if self.mip_count > 1 else 0)

    @property
    def pitch_or_size(self):
        return self.spans[0] if self.dxgi_format == BC6H_UF16 else self.width * 8

    @property
    def caps(self):
        return TEXTURE_CAPS | (MIP_CAPS if self.mip_count > 1 else 0)


def encode(layout, native):
    if len(native) != sum(layout.spans):
        raise ValueError('HDR pixel data do not match the original mip chain')
    words = (124, layout.flags, layout.height, layout.width, layout.pitch_or_size, 0,
             layout.mip_count, *([0] * 11), 32, 4, FOURCC, *([0] * 5),
             layout.caps, 0, 0, 0, 0, layout.dxgi_format, TEXTURE_2D, 0, 1, 0)
    return bytearray(b'DDS ' + struct.pack('<36I', *words)) + native


def read(layout, dds):
    if len(dds) != DDS_HEADER_SIZE + sum(layout.spans) or dds[:4] != b'DDS ':
        raise ValueError('Choose a DX10 DDS containing exactly the original HDR mip chain')
    words = struct.unpack_from('<36I', dds, 4)
    levels = words[6] or 1
    if (words[0] != 124 or words[1] & layout.flags != layout.flags or words[1] & DEPTH
            or (words[3], words[2], levels) != (layout.width, layout.height, layout.mip_count)
            or words[5] not in (0, 1) or words[18:21] != (32, 4, FOURCC) or words[26] & layout.caps != layout.caps
            or any(words[27:30]) or words[31:35] != (layout.dxgi_format, TEXTURE_2D, 0, 1)
            or words[35] not in ((0, 3) if layout.dxgi_format == BC6H_UF16 else (0, 1))):
        raise ValueError('DDS dimensions, mip count, alpha semantics or texture format differ from the source')
    return memoryview(dds)[DDS_HEADER_SIZE:]
