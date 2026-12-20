# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only transport for the five qualified Hatoful title MenuBar fields."""

from hashlib import sha256
from struct import unpack_from

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError

PROFILE = ('profile_hatoful_boyfriend_dialogues:windows-steam-native-title-menu-labels', '2.3.0')
SCENE = 'hatoful_Data/level1'
STOCK_SHA = 'db72ac04eedeb90b1fe0f4c56a06072ff1f923fffd0e3debb29a7225e8be68fb'
STOCK_SIZE = 194320
DATA_OFFSET = 44576
MAX_OUTPUT = STOCK_SIZE + 5 * 328
# Exact v15 offset fields, relative payload offsets and native extents.
OBJECTS = (
    (31972, 91960, 72),
    (32084, 92440, 68),
    (32700, 95376, 68),
    (33484, 99208, 68),
    (33568, 99568, 72),
)


def selected(profile, plan, extras):
    combined = (profile['profile_id'], profile['version']) in (('profile_hatoful_boyfriend_dialogues:windows-steam-native-language-title-menu', '2.4.0'), ('profile_hatoful_boyfriend_dialogues:windows-steam-native-language-title-menu-reviewed-scene-controls', '2.5.0'))
    if not combined and (profile['profile_id'], profile['version']) != PROFILE:
        return False
    files = ([row for row in plan['files'] if row['name']==SCENE] if combined else plan['files'])
    if (extras and not combined) or len(files) != 1:
        raise PatchError('invalid_outputs')
    row, = files
    if (row['name'], row['path'], row['size'], row['sha256']) != (SCENE, SCENE, STOCK_SIZE, STOCK_SHA):
        raise PatchError('source_changed')
    return True


def _printable(raw):
    try:
        return raw.decode('utf8').isprintable()
    except UnicodeDecodeError:
        return False


def verified_copies(before, after):
    if (len(before) != STOCK_SIZE or sha256(before).hexdigest() != STOCK_SHA
            or not STOCK_SIZE < len(after) <= MAX_OUTPUT):
        raise PatchError('invalid_outputs')
    if unpack_from('>I', after, 4)[0] != len(after):
        raise PatchError('output_changed')
    copies = []
    previous, append_at = 8, STOCK_SIZE
    copies.append((0, 0, 4))
    metadata = []
    for offset, relative, size in OBJECTS:
        new_relative, new_size = unpack_from('<II', after, offset)
        if (new_relative, new_size) == (relative, size):
            continue
        copies.append((previous, previous, offset - previous))
        previous = offset + 8
        start = DATA_OFFSET + new_relative
        expected = append_at + (-(append_at - DATA_OFFSET) % 8)
        if start != expected or any(after[append_at:start]) or not 68 <= new_size <= 320:
            raise PatchError('output_changed')
        body = after[start:start + new_size]
        if len(body) != new_size:
            raise PatchError('output_changed')
        label_size, = unpack_from('<I', body, 12)
        stop = 16 + label_size
        tail = stop + (-label_size % 4)
        source = DATA_OFFSET + relative
        if (not 0 < label_size <= 255 or new_size != tail + 48 or any(body[stop:tail])
                or not _printable(body[16:stop]) or body[:12] != before[source:source + 12]
                or body[tail:] != before[source + size - 48:source + size]
                or body == before[source:source + size]):
            raise PatchError('output_changed')
        metadata.extend(((source, start, 12), (source + size - 48, start + tail, 48)))
        append_at = start + new_size
    if not metadata or append_at != len(after):
        raise PatchError('output_changed')
    copies.append((previous, previous, STOCK_SIZE - previous))
    copies.extend(metadata)
    # Check before writing the wire. All unchanged original bytes, including
    # physical object bodies made obsolete by v15 append, must match stock.
    if any(before[origin:origin + length] != after[destination:destination + length]
           for origin, destination, length in copies):
        raise PatchError('output_changed')
    return tuple(copies)


def write(item, original, target, output, checkpoint):
    original.seek(0)
    target.seek(0)
    before, after = original.read(STOCK_SIZE + 1), target.read(MAX_OUTPUT + 1)
    stock = {'size': len(before), 'sha256': sha256(before).hexdigest()}
    changed = {'size': len(after), 'sha256': sha256(after).hexdigest()}
    if (item['name'] != SCENE or item['path'] != SCENE
            or item['original'] != stock or item['output'] != changed):
        raise PatchError('invalid_outputs')
    copies = verified_copies(before, after)
    return encode(original, target, output, stock['size'], changed['size'], copies, checkpoint)
