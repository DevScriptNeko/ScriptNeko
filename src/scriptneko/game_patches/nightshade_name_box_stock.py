# SPDX-License-Identifier: GPL-3.0-only
"""Exact Nightshade MES roster using the existing 1.12 stock-only wire families."""

from hashlib import sha256
import json
from pathlib import Path

from scriptneko.game_patches import delta, midblock_window as mid, short_resize_stock_delta as resize
from scriptneko.game_patches import short_stock_delta as equal
from scriptneko.game_patches.dal_segno_mes_stock import check_stream
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.norco_full_stock_delta import balanced, widths
from . import midblock_shrink as shrink

GRAPHIC = 'AdvData/GRP/SYSTEM/chip_name.CRX'
GRAPHIC_PIN = (1873, 'e3f0adb84baf037248b8a461ee17135c0d4a75f7ef3c1c3ad468bf2fa536ef0e')
PROFILE_IDS = ('profile_nightshade_localization:en-native-literal-name-boxes', 'profile_nightshade_localization:ja-native-literal-name-boxes')
VERSION = '1.3.8'
WARNING_PROFILE = 'profile_nightshade_localization:en-native-literal-name-boxes-and-warning-graphics'
WARNING_VERSION = '1.3.9'
WARNING_GRAPHICS = {'AdvData/GRP/SYSTEM/attention.CRX': (16345, 'c3e9363d48fc67f56c894090ef93c55fd428becbabecf0e0168146e248411ce7'), 'AdvData/GRP/SYSTEM/attention_eng.CRX': (17002, '0c1ab9fa4ef0b42d25a6ca5b36d99a88875e2f3d0bbff4de0d19ab2c93348519')}

def warning_profile(profile):
    return profile.get('version') == WARNING_VERSION and profile.get('profile_id') in (WARNING_PROFILE, 'profile_nightshade_localization:ja-native-literal-name-boxes-and-warning-graphics')


def applies(profile):
    return warning_profile(profile) or (profile.get('version') == VERSION and profile.get('profile_id') in PROFILE_IDS)


ROSTER_SHA = '1cf60ec2213b24ae2102182a797eb33da48f65f9047998e95009de3b3b4703f8'
ROSTER_PATH = Path(__file__).with_name('name_box_stock_roster_138.json')
ROSTER_BYTES = ROSTER_PATH.read_bytes()
if sha256(ROSTER_BYTES).hexdigest() != ROSTER_SHA:
    raise RuntimeError('Nightshade source roster changed')
STOCK = json.loads(ROSTER_BYTES)
if STOCK.keys() != set(PROFILE_IDS) or sorted(map(len, STOCK.values())) != [119, 122]:
    raise RuntimeError('Nightshade exact edition roster changed')


def dialect(before, after):
    if (type(before) is not int or type(after) is not int
            or not 0 < before < 2 * delta.BLOCK or not 0 < after <= resize.MAX_TARGET_BYTES):
        raise PatchError('limit')
    if before < delta.BLOCK:
        if after == before:
            return equal.ALGORITHM
        return resize.ALGORITHM
    if mid.valid_sizes(before, after):
        return mid.ALGORITHM
    if shrink.valid_sizes(before, after):
        return shrink.ALGORITHM
    if after < delta.BLOCK:
        raise PatchError('limit')
    widths(before, after)
    return delta.ALGORITHM


def choose(profile, name, path, original, target):
    if not applies(profile):
        raise PatchError('invalid_outputs')
    if original == target:
        return None
    warnings = WARNING_GRAPHICS if warning_profile(profile) else {}
    identity = profile['profile_id']
    if warning_profile(profile):
        identity = 'profile_nightshade_localization:ja-native-literal-name-boxes' if identity == 'profile_nightshade_localization:ja-native-literal-name-boxes-and-warning-graphics' else PROFILE_IDS[0]
    roster = STOCK[identity]
    reference = GRAPHIC_PIN if name == GRAPHIC else warnings.get(name, roster.get(name))
    if name != path or reference is None or original != dict(zip(('size', 'sha256'), reference, strict=True)):
        raise PatchError('source_changed')
    return dialect(original['size'], target['size'])


def needs_shrink(profile, plan, by_name):
    required = False
    for row in plan['files']:
        name = row['name']
        keys = ('size', 'sha256')
        original = {key: row[key] for key in keys}
        output = {key: by_name[name][key] for key in keys}
        algorithm = choose(profile, name, row['path'], original, output)
        required |= algorithm == shrink.ALGORITHM
    return required


def write(profile, row, stock, edited, destination, checkpoint=None, progress=None):
    original, target = row['original'], row['output']
    algorithm = choose(profile, row['name'], row['path'], original, target)
    if algorithm is None or algorithm != row['payload']['algorithm']:
        raise PatchError('invalid_outputs')
    check = checkpoint or (lambda: None)
    check()
    if algorithm == delta.ALGORITHM:
        if stock.seek(0, 2) != original['size'] or edited.seek(0, 2) != target['size']:
            raise PatchError('output_changed')
        result = balanced(stock, edited, destination, original['size'], target['size'], check)
    else:
        codecs = {equal.ALGORITHM: equal, resize.ALGORITHM: resize, mid.ALGORITHM: mid, shrink.ALGORITHM: shrink}
        before = check_stream(stock, original, 'source_changed')
        after = check_stream(edited, target, 'output_changed')
        wire = codecs[algorithm].encode(before, after)
        check()
        if destination.write(wire) != len(wire):
            raise PatchError('invalid_outputs')
        result = {'original_sha256': original['sha256'], 'output_sha256': target['sha256'], 'literal_bytes': 0}
    if (result['original_sha256'], result['output_sha256'], result['literal_bytes']) != (
        original['sha256'], target['sha256'], 0
    ):
        raise PatchError('source_changed')
    if progress:
        progress(target['size'])
    return result
