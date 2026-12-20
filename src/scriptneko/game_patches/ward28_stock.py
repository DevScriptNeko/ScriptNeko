# SPDX-License-Identifier: GPL-3.0-only
"""Limit the Ward compound-chat installer to 39 authored rows and the FIMG atlas."""

from plugins.vn_unity_container.grasshopper_message import CONTROLS, FIELDS, GrasshopperMessageTable, locale_envelope
from plugins.vn_unity_container.serialized import SerializedArchiveCodec
from plugins.vn_unity_container.ward_fimg import decode as decode_font
from scriptneko.game_patches import ward26_stock, ward27_stock
from scriptneko.game_patches.delta import _check
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError

from plugins.vn_unity_container.grasshopper_message import sender_spans


PROFILE = ('profile_the_25th_ward:windows-steam-native-compound-chat-speakers', '2.8.0')
ROWS = {
    1074:frozenset('P02_EV02_024 P02_EV02_028 P02_EV04_044 P02_EV04_050 P02_EV04_055 P02_EV04_060 P02_EV04_061 P02_EV04_065'.split()),
    1086:frozenset('P05_EV05_012 P05_EV05_018 P05_EV05_023 P05_EV05_024'.split()),
    1097:frozenset('''P01_EV02_013 P01_EV02_014 P01_EV02_015 P01_EV02_019 P01_EV02_020 P01_EV02_021 P01_EV02_025
        P01_EV02_026 P01_EV02_027 P01_EV02_031 P01_EV02_032 P01_EV02_033 P01_EV02_039_01 P01_EV02_039_02 P01_EV02_040
        P01_EV04_025 P01_EV05_015_002 P01_EV05_015_003 P01_EV05_015_004 P01_EV05_064 P01_EV05_065 P01_EV05_066
        P01_EV05_067 P01_EV05_068 P01_EV05_072 P01_EV05_073 P01_EV05_074'''.split()),
}


def require(condition):
    if not condition:
        raise PatchError('ward_28_compound_chat_stock_scope')


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def validate_plan(profile, plan, outputs, extras):
    if not matches(profile):
        return
    resources, sidecar = ward26_stock.ASSET, ward26_stock.RESS
    declared = {row['name']:row for row in plan['files']}
    targets = {row['name']:row for row in outputs}
    require(not extras and len(plan['files']) == len(outputs) == 2 and declared.keys() == targets.keys() == {resources, sidecar})
    for name in declared:
        source, target = declared[name], targets[name]
        pin = source['size'], source['sha256']
        require(source['path'] == name and pin == ward26_stock.PINS[name])
        require((pin == (target['size'], target['sha256'])) == (name == sidecar))


def same_sender_shape(before, after):
    old, new = sender_spans(before), sender_spans(after)
    if len(old) != len(new) or len(old) < 2 or before[:old[0][0]] != after[:new[0][0]]:
        return False
    return all(a[3] == b[3] and before[a[0]:a[1]] == after[b[0]:b[1]]
               and CONTROLS.findall(before[a[1]:a[2]]) == CONTROLS.findall(after[b[1]:b[2]])
               for a, b in zip(old, new, strict=True))


def authored_locale(before, after, row_keys):
    codec = GrasshopperMessageTable()
    authorized = {f'message-{key}' for key in row_keys}
    admitted = []
    for locale in FIELDS:
        prefix = locale_envelope(locale)
        original = codec.parse(prefix + before, ward27_stock.MESSAGE_CONFIG)
        result = codec.parse(prefix + after, ward27_stock.MESSAGE_CONFIG)
        prior = {unit.key:unit.source for unit in original.units}
        revisions = {unit.key:unit.source for unit in result.units}
        require(prior.keys() == revisions.keys())
        changes = {key:value for key, value in revisions.items() if prior[key] != value}
        if (changes and changes.keys() <= authorized and all(same_sender_shape(prior[key], value) for key,value in changes.items())
                and codec.render(original, changes, ward27_stock.MESSAGE_CONFIG) == result.raw):
            admitted.append(locale)
    require(len(admitted) == 1)
    return admitted[0]


def checked_stock_scope(original, target, checkpoint):
    archive = SerializedArchiveCodec()
    locales = set()
    try:
        before, after = (archive.inspect(stream, ward26_stock.CONFIG) for stream in (original, target))
        begin, size = before.state.data_offset, before.state.size
        require(begin == after.state.data_offset and len(before.members) == len(after.members))
        for offset in range(begin, size, 1024**2):
            _check(checkpoint)
            length = min(size - offset, 1024**2)
            require(exact(original, offset, length) == exact(target, offset, length))
        for source, output in zip(before.members, after.members, strict=True):
            _check(checkpoint)
            left, right = source.state, output.state
            if left == right:
                continue
            path_id = left.path_id
            require(left.class_id == 49 and (path_id in ROWS or path_id == ward27_stock.ATLAS))
            require(0 < left.size <= ward26_stock.RECORD_LIMIT and 0 < right.size <= ward26_stock.RECORD_LIMIT)
            original_raw = exact(original, begin + left.relative_offset, left.size)
            target_raw = exact(target, begin + right.relative_offset, right.size)
            if path_id == ward27_stock.ATLAS:
                font = decode_font(original_raw)
                end = font.image_start + font.image_size
                require(len(original_raw) == len(target_raw) and target_raw[:font.image_start] == original_raw[:font.image_start]
                        and target_raw[end:] == original_raw[end:])
                decode_font(target_raw)
            else:
                locales.add(authored_locale(original_raw, target_raw, ROWS[path_id]))
        require(len(locales) <= 1)
    except (FormatError, GameAssetError, ValueError) as error:
        raise PatchError('ward_28_compound_chat_stock_scope') from error


def write(original, target, sink, item, checkpoint=None, progress=None):
    require(item['name'] == ward26_stock.ASSET)
    checked_stock_scope(original, target, checkpoint)
    return ward26_stock.write(original, target, sink, item, checkpoint, progress)
