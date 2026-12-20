# SPDX-License-Identifier: GPL-3.0-only
"""Use the verified Caffeine RPA directory to make stock-dependent script deltas."""

from pathlib import Path

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.game_assets.plugins import _scope
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import hash_stream


PROFILE = ('profile_caffeine_victorias_legacy_graphics:windows-base-verified-camera-continuation-speakers', '1.14.0')
SOURCE = 'game/scripts.rpa'
ORIGINAL = {'size': 54_285_642, 'sha256': 'e9e5fd79eedd31072276c6597f412b350b7a9171808cd6584782b6f91c06c026'}
CODEC = 'vn_renpy_container:rpa3-py2'
CONFIG = {'variant': 'rpa-3.0-python2-single-segment-v1'}
FIELD = 'caffeine_camera_scripts_stock_copy_ranges'
FILE_COUNT = 1198


def matches(profile):
    return (canonical_profile_id(profile.get('profile_id')), profile.get('version')) == PROFILE


def require(value):
    if not value:
        raise PatchError('invalid_outputs')


def copy_ranges(codec, original, changed, check):
    before = codec.inspect(original, CONFIG)
    after = codec.inspect(changed, CONFIG)
    require(len(before.members) == len(after.members) == FILE_COUNT)
    spans = []
    for stock, rebuilt in zip(before.members, after.members, strict=True):
        check()
        require((stock.key, stock.name) == (rebuilt.key, rebuilt.name))
        if stock.size and stock.size == rebuilt.size:
            if codec.copy(original, stock.state.offset, stock.size) == codec.copy(changed, rebuilt.state.offset, rebuilt.size):
                spans.append((stock.state.offset, rebuilt.state.offset, stock.size))
    combined = []
    for offset, target_at, length in sorted(spans, key=lambda span: span[1]):
        if combined:
            old_at, last_at, last_size = combined[-1]
            if old_at + last_size == offset and last_at + last_size == target_at:
                combined[-1] = old_at, last_at, last_size + length
                continue
        combined.append((offset, target_at, length))
    return tuple(combined)


def prepare(runtime, profile, plan, outputs, originals, check):
    if not matches(profile):
        return outputs
    rows = [row for row in outputs if row['name'] == SOURCE]
    if not rows:
        return outputs
    require(len(rows) == 1)
    patch, = rows
    bases = [row for row in plan['files'] if row['name'] == SOURCE]
    require(len(bases) == 1 and all(bases[0][key] == value for key, value in ORIGINAL.items()) and bases[0]['path'] == SOURCE)
    if all(patch[key] == value for key, value in ORIGINAL.items()):
        return outputs
    base, target = map(Path, (originals[SOURCE], patch['path']))
    with (runtime.plugins.operation('vn_renpy_container', invocation=_scope()) as context,
          open_readonly(base.parent, base.name, prevent_changes=True, writable_parents=True) as original,
          open_readonly(target.parent, target.name, prevent_changes=True, writable_parents=True) as changed):
        require(hash_stream(original, ORIGINAL['size'], check) == ORIGINAL)
        require(hash_stream(changed, patch['size'], check) == {key: patch[key] for key in ('sha256', 'size')})
        codec = context.archive_codecs[CODEC]
        ranges = copy_ranges(codec, original, changed, check)
        require(ranges)
    return [row | {FIELD: ranges} if row is patch else row for row in outputs]


def write(profile, item, exported, original, target, destination, check):
    require(matches(profile) and item['name'] == item['path'] == SOURCE and item['original'] == ORIGINAL)
    require(type(exported.get(FIELD)) is tuple and exported[FIELD])
    return encode(original, target, destination, ORIGINAL['size'], item['output']['size'], exported[FIELD], check)
