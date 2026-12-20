# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only append transport for the two exact NORCO Resources files."""
from struct import unpack

from scriptneko.game_patches.delta import BLOCK, CHUNK
from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_norco_en_locale:windows-local-english-resource-labels-stock-only', '1.6.1')
ASSET = 'norco_Data/resources.assets'
STREAM = ASSET + '.resS'
STOCK = {
    ASSET: {'size':9763696, 'sha256':'df2a8097eddce7364853203a4b9e8fab1c74fdfc459effbee8dfce48f01da790'},
    STREAM: {'size':32661520, 'sha256':'20dc9f555a065594f7e0fefb2c30e78e08fa3ac86f76b1d4cac809918ba2d897'},
}
APPEND_LIMIT = 256 * 1024**2


def applies(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def unchanged_body_start(original, target, stock_size, target_size):
    if not BLOCK <= stock_size < target_size <= stock_size + APPEND_LIMIT:
        raise PatchError('invalid_outputs')
    before, after = exact(original, 0, 48), exact(target, 0, 48)
    if before[:8] != after[:8] or before[16:24] != after[16:24] or before[32:] != after[32:]:
        raise PatchError('invalid_outputs')
    if unpack('>I', before[8:12])[0] != 22 or before[8:16] != after[8:16] or before[16:20] != bytes(4):
        raise PatchError('invalid_outputs')
    old_length, begin, reserve = unpack('>QQQ', before[24:])
    new_length, next_begin, next_reserve = unpack('>QQQ', after[24:])
    if (old_length, new_length, reserve, next_reserve) != (stock_size, target_size, 0, 0):
        raise PatchError('invalid_outputs')
    if not 48 <= begin == next_begin < stock_size:
        raise PatchError('invalid_outputs')
    return begin


def write(item, original, target, wire, checkpoint, progress):
    name = item['name']
    if name != item['path'] or name not in STOCK or item['original'] != STOCK[name]:
        raise PatchError('invalid_outputs')
    before, after = item['original']['size'], item['output']['size']
    if not BLOCK <= before < after <= before + APPEND_LIMIT:
        raise PatchError('invalid_outputs')
    begin = unchanged_body_start(original, target, before, after) if name == ASSET else 0
    # Both native writers are append-only. For SerializedFile the header
    # is mutable; for resS no stock prefix bytes are mutable.
    for offset in range(begin, before, CHUNK):
        checkpoint()
        size = min(CHUNK, before - offset)
        if exact(original, offset, size) != exact(target, offset, size):
            raise PatchError('invalid_outputs')
    facts = encode(original, target, wire, before, after, ((begin, begin, before - begin),), checkpoint)
    if (facts['literal_bytes'] or facts['original_sha256'] != item['original']['sha256']
            or facts['output_sha256'] != item['output']['sha256']):
        raise PatchError('invalid_outputs')
    progress(after)
    return facts
