# SPDX-License-Identifier: GPL-3.0-only
"""Stock-bound Root Double transport for the exact five English recipes."""
from io import BytesIO

from plugins.vn_yeti_regista import sdk_candidate as base
from plugins.vn_yeti_regista_complete_text import sn_repack_policy, sn_text
from plugins.vn_yeti_regista_extra_text import sn_compact, supplemental_sdk as extra

from . import delta, root_double_base_sn_stock as core, root_double_combined_text_stock as combined
from . import root_double_graphics_stock as graphics
from .delta_shifted_xor import encode
from .reader import require


PROFILE = ('profile_root_double_native:windows-steam-438130-en-full-scenario-and-static-art', '1.2.0')
BASE_SN = ('profile_root_double_native:windows-steam-438130-en-sn-only', '1.0.0')
EXTRA_SN = (extra.PROFILE, extra.VERSION)
FULL_ART = {PROFILE, graphics.PROFILE}
ROUTES = {BASE_SN, EXTRA_SN, combined.PROFILE} | FULL_ART
PROFILE_IDS = {identity for identity, _ in ROUTES}
GRAPHIC_NAMES = graphics.CPK.keys() | graphics.FONT.keys()
GRAPHIC_IDENTITY = dict(zip(('profile_id', 'version'), graphics.PROFILE, strict=True))
TEXT_IDENTITY = dict(zip(('profile_id', 'version'), combined.PROFILE, strict=True))


def owns(profile):
    return profile.get('profile_id') in PROFILE_IDS


def identity(profile):
    return profile.get('profile_id'), profile.get('version')


def approved(profile, source, original, output):
    route = identity(profile)
    name = source.get('name')
    require(route in ROUTES and name == source.get('path'), 'invalid_outputs')
    if name == core.NAME:
        return combined.approved(TEXT_IDENTITY, source, original, output)
    require(route in FULL_ART and name in GRAPHIC_NAMES, 'invalid_outputs')
    return graphics.approved(name, original, output)


def legacy_spans(route, old, target, checkpoint):
    if route == EXTRA_SN:
        formatter, config = extra.RootDoubleExtraScene(), extra.SETTINGS
        build = sn_compact.pack_preserving
    else:
        formatter, config = base.RootDoubleScene(), base.SETTINGS
        build = sn_repack_policy.build
    stock = sn_text.scenes(sn_text.lzss.unpack(old))
    authored = sn_text.scenes(sn_text.lzss.unpack(target))
    require(stock[-1] == authored[-1], 'output_changed')
    edited = 0
    for before, after in zip(stock[:-1], authored[:-1], strict=True):
        if before == after:
            continue
        checkpoint()
        original = formatter.parse(before, config)
        reopened = formatter.parse(after, config)
        previous = {unit.key: (unit.source, unit.speaker) for unit in original.units}
        replacement = {unit.key: (unit.source, unit.speaker) for unit in reopened.units}
        require(previous.keys() == replacement.keys()
                and all(previous[key][1] == speaker for key, (_, speaker) in replacement.items()), 'output_changed')
        values = {key: value for key, (value, _) in replacement.items() if previous[key][0] != value}
        require(values and formatter.render(original, values, config) == after, 'output_changed')
        edited += len(values)
    require(edited > 0, 'output_changed')
    checkpoint()
    canonical, spans = build(old, stock, authored)
    require(canonical == target, 'output_changed')
    return spans or core.stock_copies(old, target)


def write(profile, row, original, target, destination, checkpoint, progress):
    algorithm = approved(profile, row, row['original'], row['output'])
    require(row['payload']['algorithm'] == algorithm == delta.ALGORITHM, 'invalid_outputs')
    if row['name'] != core.NAME:
        return graphics.write(GRAPHIC_IDENTITY, row, original, target, destination, checkpoint, progress)
    route = identity(profile)
    if route in (PROFILE, combined.PROFILE):
        result = combined.write(TEXT_IDENTITY, row, original, target, destination, checkpoint)
    else:
        old = core.read_checked(original, row['original'])
        new = core.read_checked(target, row['output'])
        spans = legacy_spans(route, old, new, checkpoint)
        result = encode(BytesIO(old), BytesIO(new), destination, len(old), len(new), spans, checkpoint)
        require(result['original_sha256'] == row['original']['sha256']
                and result['output_sha256'] == row['output']['sha256']
                and result['literal_bytes'] == 0, 'output_changed')
    progress(row['output']['size'])
    return result
