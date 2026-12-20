# SPDX-License-Identifier: GPL-3.0-only
"""Address the native subresources of the plain Trails DDS families."""

from dataclasses import dataclass
from struct import pack_into

from .wire_dds import fact


BC1 = 'fourcc:DXT1'
BC4 = 'fourcc:BC4U'
BC7 = 'dxgi:98'
RGBA = 'mask:41:20:ff:ff00:ff0000:ff000000'
BLOCK_BYTES = {BC1: 8, BC4: 8, BC7: 16}


@dataclass(frozen=True)
class Surface:
    face: int
    level: int
    width: int
    height: int
    offset: int
    length: int


def layout(header, extent):
    fields = fact(header, extent)
    if len(fields) == 1:
        raise ValueError(fields[0])
    family, width, height, _pitch, depth, levels, caps2, dx10, _extent = fields
    if depth > 1 or family not in (*BLOCK_BYTES, RGBA):
        raise ValueError('Unsupported packed DDS encoding or volume')
    if family == BC7 and (len(dx10) != 4 or dx10[:3] != (3, 0, 1)):
        raise ValueError('Unsupported DX10 DDS resource shape')
    if caps2 and (family != BC1 or caps2 != 0xfe00):
        raise ValueError('Unsupported DDS cubemap face flags')
    offset = 148 if family == BC7 else 128
    surfaces = []
    for face in range(6 if caps2 else 1):
        for level in range(levels):
            w, h = max(1, width >> level), max(1, height >> level)
            if family == RGBA:
                length = w * h * 4
            else:
                length = ((w + 3) // 4) * ((h + 3) // 4) * BLOCK_BYTES[family]
            surfaces.append(Surface(face, level, w, h, offset, length))
            offset += length
    if offset != extent:
        raise ValueError(f'Packed DDS subresources end at {offset}, expected {extent}')
    return family, surfaces


def standalone(header, family, surface, pixels):
    """Create a single-subresource DDS for an independent stock-format decoder."""
    prefix = bytearray(header[:148 if family == BC7 else 128])
    pitch = surface.width * 4 if family == RGBA else surface.length
    pack_into('<IIIII', prefix, 12, surface.height, surface.width, pitch, 0, 1)
    pack_into('<II', prefix, 108, 0x1000, 0)
    return bytes(prefix) + pixels
