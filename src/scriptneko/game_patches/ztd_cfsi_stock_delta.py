# SPDX-License-Identifier: GPL-3.0-only
"""Validate a canonical CFSI append and reuse the stock-relative installer delta."""
from collections.abc import Mapping
import re

from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import GameAssetError

PROFILE = ('profile_zero_time_dilemma:windows-311240-en-extended-wrapper-actors', '1.2.0')
SOURCE = '00000000.cfsi'
STOCK = {'size': 1172628832, 'sha256': 'e8d48f297e82ffe06df358e4f0dbf3f347b7efe76f3ed2fdab70e96e04860bb1'}
MAX_HEADER = 2 * 1024**2
MAX_APPEND = 96 * 1024**2
EN_SUBTITLES = re.compile(r'locale/s[0-9]{2}[a-z]{2}[0-9]\.bin')


def applies(profile, item):
    return (isinstance(profile, Mapping)
            and (profile.get('profile_id'), profile.get('version')) == PROFILE
            and item['name'] == item['path'] == SOURCE)


def admitted(name):
    return (name == 'locale/us.mo' or EN_SUBTITLES.fullmatch(name) is not None
            or name.endswith(('.dds', '.png')))


def spans(original, target, source_size, output_size):
    from plugins.vn_zero_escape_cfsi.archive import directory, ENTRY

    require(source_size < output_size <= source_size + MAX_APPEND, 'invalid_outputs')
    before, base, (old_size, _) = directory(original)
    after, revised_base, (new_size, _) = directory(target)
    require(base == revised_base <= MAX_HEADER and old_size == source_size
            and new_size == output_size and len(before) == len(after), 'invalid_outputs')
    proposed_header = bytearray(exact(original, 0, base))
    edited = []
    for left, right in zip(before, after, strict=True):
        require((left.name, left.record) == (right.name, right.record), 'invalid_outputs')
        if (left.offset, left.size) != (right.offset, right.size):
            require(admitted(left.name) and right.size > 0, 'invalid_outputs')
            edited.append(right)
            ENTRY.pack_into(proposed_header, right.record, right.offset // 16, right.size)
    require(bool(edited) and proposed_header == exact(target, 0, base), 'invalid_outputs')
    cursor = source_size
    for member in sorted(edited, key=lambda row: row.offset):
        position = base + member.offset
        require(position == (cursor + 15) & ~15 and not any(exact(target, cursor, position - cursor)),
                'invalid_outputs')
        cursor = position + member.size
    require(cursor == output_size, 'invalid_outputs')
    return ((base, base, source_size - base),)


def write(item, original, target, output, checkpoint):
    require(item['original'] == STOCK, 'source_changed')
    expected = item['output']
    source_size, output_size = STOCK['size'], expected['size']
    try:
        copies = spans(original, target, source_size, output_size)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    result = encode(original, target, output, source_size, output_size, copies, checkpoint)
    require(result['original_sha256'] == STOCK['sha256'], 'source_changed')
    require(result['output_sha256'] == expected['sha256'] and result['literal_bytes'] == 0, 'output_changed')
    return result
