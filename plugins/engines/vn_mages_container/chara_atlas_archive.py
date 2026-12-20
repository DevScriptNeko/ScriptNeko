# SPDX-License-Identifier: GPL-3.0-only
"""Stage two-member writes for exact CHAOS;CHILD sprite atlases and layouts."""
from io import BytesIO
from struct import iter_unpack, unpack_from

import numpy as np
from PIL import Image

from .archive import MAX_MEMBER
from .zlib_archive import MpkZlibArchiveCodec
from scriptneko.sdk import GameAssetError


def require(condition, message):
    if not condition:
        raise GameAssetError('sprite_layout', message)


def inspect(layout, atlas):
    width, height = atlas.size
    require(32 <= width <= 8192 and 32 <= height <= 8192 and width * height <= 32 * 1024**2
            and width % 32 == height % 32 == 0, 'Unexpected sprite atlas geometry')
    require(len(layout) >= 8, 'Incomplete sprite layout header')
    variants, tiles = unpack_from('<II', layout)
    descriptor_end = 8 + variants * 12
    coordinates_end = descriptor_end + tiles * 16
    require(0 < variants <= 4096 and 0 < tiles <= 1_000_000 and len(layout) == coordinates_end + tiles,
            'Unexpected sprite layout lengths')
    for _, _, reserved, kind, first, count in iter_unpack('<4BII', layout[8:descriptor_end]):
        require(reserved == 0 and kind in (0, 0x20, 0x30, 0x40, 0x60) and first + count <= tiles,
                'Unexpected sprite variant bounds or kind')
    alpha = np.asarray(atlas.convert('RGBA').getchannel('A'))
    interiors = alpha.reshape(height // 32, 32, width // 32, 32)[:, 1:31, :, 1:31].min(axis=(1, 3)) == 255
    result = bytearray()
    coordinates = []
    for dx, dy, x, y in iter_unpack('<4f', layout[descriptor_end:coordinates_end]):
        require(all(float.is_integer(value) for value in (dx, dy, x, y))
                and 1 <= x <= width - 31 and 1 <= y <= height - 31 and (x - 1) % 32 == (y - 1) % 32 == 0,
                'Sprite tile coordinates do not fit its atlas')
        offsets = (int(x), int(y))
        coordinates.append(offsets)
        result.append(int(interiors[(offsets[1] - 1) // 32, (offsets[0] - 1) // 32]))
    return variants, coordinates_end, coordinates, bytes(result)


def synchronized_layout(layout, stock_atlas, edited_atlas):
    with Image.open(stock_atlas) as old, Image.open(edited_atlas) as new:
        require(old.format == new.format == 'PNG' and old.size == new.size and old.n_frames == new.n_frames == 1,
                'Sprite replacements must be single PNG images with unchanged dimensions')
        _, boundary, _, prior = inspect(layout, old)
        require(layout[boundary:] == prior, 'Stock sprite opacity table does not agree with the original atlas')
        _, _, _, flags = inspect(layout, new)
    return layout[:boundary] + flags


class CharaAtlasArchive(MpkZlibArchiveCodec):
    codec_id = 'vn_mages_container:cc-chara-atlas-paired-mpk'

    def rebuild(self, source, index, replacements, output, config):
        self._snapshot(source, index, config)
        names = {member.name.casefold(): member for member in index.members}
        require(len(names) == 1252 and sum(name.endswith('_.lay') for name in names) == 626,
                'Archive differs from the qualified CHAOS;CHILD sprite asset scope')
        changes = dict(replacements)
        for key, image in replacements.items():
            self.cancellation.check()
            member = index.member(key)
            name = member.name.casefold()
            require(name.endswith('.png') and name[:-4] + '_.lay' in names,
                    'Only PNG atlases with original companion layouts are editable')
            layout = names[name[:-4] + '_.lay']
            require(layout.key not in replacements and image.seek(0, 2) <= MAX_MEMBER,
                    'Sprite layout edits are computed from a bounded PNG replacement')
            old, flags = BytesIO(), BytesIO()
            self.read_member(source, index, member.key, old, config)
            self.read_member(source, index, layout.key, flags, config)
            image.seek(0)
            updated = synchronized_layout(flags.getvalue(), old, image)
            image.seek(0)
            if updated != flags.getvalue():
                changes[layout.key] = BytesIO(updated)
        super().rebuild(source, index, changes, output, config)
