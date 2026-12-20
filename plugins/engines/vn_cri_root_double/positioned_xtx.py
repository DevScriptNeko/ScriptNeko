# SPDX-License-Identifier: GPL-3.0-only
"""Root Double XTX subtextures with positions relative to the background canvas."""
from struct import Struct

from plugins.vn_cri_iwaihime import texture


RECORD = Struct('<II8s')


def texture_slots(prefix, size):
    start = int.from_bytes(prefix[:4], 'little')
    if start < RECORD.size or start > len(prefix) - 32 or start % RECORD.size:
        raise ValueError('Texture table size disagrees with prefix')
    end = start
    slots = []
    for position in range(0, start, RECORD.size):
        offset, length, reserved = RECORD.unpack_from(prefix, position)
        if offset != end or not 32 < length <= size - offset or any(reserved):
            raise ValueError('Texture entry extent or reserved bytes disagree')
        slots.append((offset, length))
        end = offset + length
    if end != size:
        raise ValueError('Textures do not fill the member')
    return slots


def positioned_layout(header, size, base):
    if len(header) != texture.XTX_HEADER.size or base.offset != 0:
        texture.fail('variant', 'Expected a direct Root Double XTX child and parent')
    _, mode, _, _, width, height, left, top = texture.XTX_HEADER.unpack(header)
    if mode != 0 or not (left or top) or left + width > base.width or top + height > base.height:
        texture.fail('geometry', 'Root Double layer exceeds the original background canvas')
    # The stock Xenos pixel addressing depends on the padded child dimensions.
    geometry = texture.layout(header[:24] + bytes(8), size)
    return geometry, (left, top)
