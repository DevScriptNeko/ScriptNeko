# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for the coupled Steam Silver Case Film 2 edit."""

from contextlib import ExitStack
from pathlib import Path

from plugins.vn_unity_container.grasshopper_native import GrasshopperSerialized
from plugins.vn_unity_container.silver_case_managed_ui import CARRIER, STOCK_SHA, STOCK_SIZE
from plugins.vn_unity_container.silver_case_resources import CHAPTERS
from plugins.vn_unity_container.silver_case_ui_package import CRUNCH_INFO, MAX_CRUNCH_BYTES, NATIVE, inspect_crunch, record
from scriptneko.game_library.paths import open_readonly
from scriptneko.sdk import GameAssetError

from .delta_shifted_xor import encode, exact
from .errors import PatchError
from .reader import require


PROFILE = ('profile_the_silver_case:windows-steam-exact-film2-crunch-stock', '2.10.0')
ASSET = 'TheSilverCase_Data/resources.assets'
STREAM = ASSET + '.resS'
ALIAS = 'video/film2'
ASSET_APPEND_LIMIT = 12 * 1024**2
PINS = {
    ASSET: (1669901012, '259bba03121c9be5f2a01501edf4bca975533d70602d3d173ea1b8a800f0a875'),
    STREAM: (1863299632, 'beaacfb9dd305d5c450394431ca11026724b5f103724fa94a306341ecd81aab5'),
    CARRIER: (STOCK_SIZE, STOCK_SHA),
}


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def native_layout(original, target, target_size):
    codec = GrasshopperSerialized()
    prior, updated = [codec.inspect(stream, NATIVE) for stream in (original, target)]
    stock_size, start = prior.state.size, prior.state.data_offset
    require(stock_size == PINS[ASSET][0] and start == 492640 and updated.state.data_offset == start
            and updated.state.size == target_size and len(prior.members) == len(updated.members), 'output_changed')
    expected_prefix = bytearray(prior.state.prefix)
    expected_prefix[4:8] = updated.state.prefix[4:8]
    changes = []
    for old, new in zip(prior.members, updated.members, strict=True):
        left, right = old.state, new.state
        require((left.ordinal, left.path_id, left.class_id, left.type_id, left.offset_field, left.size_field)
                == (right.ordinal, right.path_id, right.class_id, right.type_id, right.offset_field, right.size_field),
                'output_changed')
        if left == right:
            continue
        old_at, new_at = start + left.relative_offset, start + right.relative_offset
        require(old_at < stock_size <= new_at and new_at + right.size <= target_size
                and right.relative_offset % 8 == 0, 'output_changed')
        for at in (right.offset_field, right.size_field):
            expected_prefix[at:at+4] = updated.state.prefix[at:at+4]
        changes.append((right.class_id, right.path_id, new_at, right.size))
    require(expected_prefix == updated.state.prefix, 'output_changed')
    # Ordinary native export emits the sole Crunch descriptor and a chapter,
    # then the prepared movie adapter appends the Film 2 object.
    changes.sort(key=lambda row: row[2])
    require(len(changes) == 3 and [(row[0], row[1]) for row in changes[::2]] == [(28, 633), (152, 2070)]
            and changes[1][0] == 49 and changes[1][1] in CHAPTERS, 'output_changed')
    cursor = stock_size
    for _, _, at, count in changes:
        padding = (-(cursor-start)) % 8
        require(at == cursor + padding and (not padding or not any(exact(target, cursor, padding))), 'output_changed')
        cursor = at + count
    require(cursor == target_size, 'output_changed')
    return (start, start, stock_size-start), changes[0]


def pair_plan(asset_original, asset_target, stream_original, stream_target, asset_size, stream_size):
    asset_stock, stream_stock = PINS[ASSET][0], PINS[STREAM][0]
    require(asset_stock < asset_size <= asset_stock + ASSET_APPEND_LIMIT, 'output_changed')
    require(stream_stock < stream_size <= stream_stock + 3 + MAX_CRUNCH_BYTES, 'output_changed')
    try:
        copy, (_, _, at, count) = native_layout(asset_original, asset_target, asset_size)
        binding = record(exact(asset_target, at, count), stream_size)
        padding = (-stream_stock) % 4
        require(binding.offset == stream_stock + padding and binding.offset + binding.size == stream_size, 'output_changed')
        require(not padding or not any(exact(stream_target, stream_stock, padding)), 'output_changed')
        require(stream_original.seek(0, 2) == stream_stock and stream_target.seek(0, 2) == stream_size, 'output_changed')
        data = GrasshopperSerialized().read(stream_target, binding.offset, binding.size)
        require(inspect_crunch(data) == CRUNCH_INFO, 'output_changed')
    except (GameAssetError, ValueError) as error:
        raise PatchError('output_changed') from error
    return {ASSET: (copy,), STREAM: ((0, 0, stream_stock),)}


def open_carrier(stack, path):
    require(isinstance(path, Path) and path.is_absolute(), 'invalid_outputs')
    return stack.enter_context(open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True))


def prepare(profile, files, originals, outputs, extras):
    if not matches(profile):
        return None
    require(not extras and len(files) == len(PINS) and {item['name'] for item in files} == PINS.keys(), 'invalid_outputs')
    for item in files:
        size, pin = PINS[item['name']]
        require(item['name'] == item['path'] and item['original'] == {'size': size, 'sha256': pin}, 'invalid_outputs')
    require({item['name'] for item in files if item['payload']} >= {ASSET, STREAM}, 'invalid_outputs')
    with ExitStack() as stack:
        return pair_plan(open_carrier(stack, originals[ASSET]), open_carrier(stack, outputs[ASSET]['path']),
                         open_carrier(stack, originals[STREAM]), open_carrier(stack, outputs[STREAM]['path']),
                         outputs[ASSET]['size'], outputs[STREAM]['size'])


def write(original, target, output, item, copy_spans, checkpoint=None, progress=None):
    name = item['name']
    require(name in (ASSET, STREAM) and name == item['path'], 'invalid_outputs')
    size, pin = PINS[name]
    require(item['original'] == {'size': size, 'sha256': pin}, 'invalid_outputs')
    changed = item['output']
    result = encode(original, target, output, size, changed['size'], copy_spans, checkpoint or (lambda: None))
    require(result['original_sha256'] == pin and result['output_sha256'] == changed['sha256']
            and result['literal_bytes'] == 0, 'output_changed')
    if progress:
        progress(changed['size'])
    return result
