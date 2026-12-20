# SPDX-License-Identifier: GPL-3.0-only
"""Exact native extents for the four qualified padded Brain Drive mip banks."""
from scriptneko.sdk import GameAssetError

from .cpk_spc import aligned
from .texture_image import levels
from .texture_transport import NativeTexture, TextureExtent


LAYOUTS = {
    'minigame/brain_drive/signboard_c01_01.spc': ('signboard_c01_01.srd', (15, 6, 1024, 1024, 2048, 0, 0, 48), 512),
    'minigame/brain_drive/signboard_c01_02.spc': ('signboard_c01_02.srd', (15, 6, 1024, 1024, 2048, 0, 0, 48), 512),
    'minigame/brain_drive/signboard_c01_03.spc': ('signboard_c01_03.srd', (15, 6, 1024, 1024, 2048, 0, 0, 48), 512),
    'minigame/brain_drive/type0002_lightglow_03.spc': ('type0002_lightglow_03.srd', (17, 2, 512, 512, 2048, 0, 0, 48), 1024),
}


def padded_texture(outer_name, srd_name, shape, resources, bank_member, bank):
    """Return native data extents after qualifying geometry and zero padding."""
    if not isinstance(outer_name, str) or not isinstance(srd_name, str):
        raise GameAssetError('variant', 'Expected qualified Brain Drive texture names')
    qualified = LAYOUTS.get(outer_name.casefold())
    if (qualified is None or qualified[:2] != (srd_name.casefold(), tuple(shape))
            or type(bank_member) is not int or bank_member < 0 or type(bank) is not bytes
            or tuple(resources) != ((0x40000000, len(bank)),)):
        raise GameAssetError('variant', 'Unqualified padded Brain Drive resource')
    fmt, _, width, height, *_ = shape
    count = max(width, height).bit_length()
    extents = []
    current = 0
    for _, _, start, end in levels(fmt, width, height, count):
        length = end - start
        stop = current + length
        following = aligned(stop, qualified[2])
        if following > len(bank) or any(memoryview(bank)[stop:following]):
            raise GameAssetError('extent', 'Padded native texture has a changed gap or bank extent')
        extents.append(TextureExtent(bank_member, current, length))
        current = following
    if current != len(bank):
        raise GameAssetError('extent', 'Padded native texture bank does not close exactly')
    return NativeTexture(width, height, fmt, tuple(extents))
