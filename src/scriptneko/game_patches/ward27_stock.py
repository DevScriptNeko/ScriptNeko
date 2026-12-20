# SPDX-License-Identifier: GPL-3.0-only
"""Bound the Ward inline-chat patch to the admitted source rows and one FIMG atlas."""

from plugins.vn_unity_container.grasshopper_message import GrasshopperMessageTable, VARIANT, locale_envelope
from plugins.vn_unity_container.serialized import SerializedArchiveCodec
from plugins.vn_unity_container.ward_fimg import decode as decode_font
from scriptneko.game_patches import ward26_stock
from scriptneko.game_patches.delta import _check
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError


PROFILE = ('profile_the_25th_ward:windows-steam-native-inline-chat-speakers', '2.7.0')
ATLAS = 1083
ROWS = {
    1074: frozenset('''P02_EV02_026 P02_EV02_027 P02_EV03_015 P02_EV03_016 P02_EV03_017 P02_EV03_018
        P02_EV03_019 P02_EV03_020 P02_EV03_028 P02_EV03_032 P02_EV03_036 P02_EV03_040 P02_EV03_044
        P02_EV03_049 P02_EV03_059 P02_EV03_078 P02_EV03_079 P02_EV04_042 P02_EV04_043 P02_EV04_048
        P02_EV04_049 P02_EV04_054 P02_EV04_059 P02_EV04_062'''.split()),
    1086: frozenset('P05_EV05_010 P05_EV05_011 P05_EV05_016 P05_EV05_017 P05_EV05_022'.split()),
    1097: frozenset(('P01_EV05_015_005', 'P01_EV05_020')),
}
MESSAGE_CONFIG = {'variant': VARIANT, 'table': 'MessageDic'}


def require(condition):
    if not condition:
        raise PatchError('ward_27_inline_chat_stock_scope')


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def validate_plan(profile, plan, outputs, extras):
    if not matches(profile):
        return
    resources, sidecar = ward26_stock.ASSET, ward26_stock.RESS
    declared = {row['name']: row for row in plan['files']}
    targets = {row['name']: row for row in outputs}
    require(not extras and declared.keys() == targets.keys() == {resources, sidecar})
    for name in declared:
        source, target = declared[name], targets[name]
        source_pin = source['size'], source['sha256']
        target_pin = target['size'], target['sha256']
        require(source['path'] == name and source_pin == ward26_stock.PINS[name])
        require((source_pin == target_pin) == (name == sidecar))


def authored_locale(before, after, row_keys):
    codec = GrasshopperMessageTable()
    authorized = {f'message-{key}' for key in row_keys}
    admitted = []
    for locale in ('en', 'ja'):
        prefix = locale_envelope(locale)
        original = codec.parse(prefix + before, MESSAGE_CONFIG)
        result = codec.parse(prefix + after, MESSAGE_CONFIG)
        prior = {unit.key: unit.source for unit in original.units}
        revisions = {unit.key: unit.source for unit in result.units}
        require(prior.keys() == revisions.keys())
        changes = {key: value for key, value in revisions.items() if prior[key] != value}
        if changes and changes.keys() <= authorized and codec.render(original, changes, MESSAGE_CONFIG) == result.raw:
            admitted.append(locale)
    require(len(admitted) == 1)
    return admitted[0]


def checked_stock_scope(original, target, checkpoint):
    codec = SerializedArchiveCodec()
    locales = set()
    try:
        before, after = (codec.inspect(stream, ward26_stock.CONFIG) for stream in (original, target))
        data_start, stock_size = before.state.data_offset, before.state.size
        require(data_start == after.state.data_offset and len(before.members) == len(after.members))
        for offset in range(data_start, stock_size, 1024**2):
            _check(checkpoint)
            amount = min(stock_size - offset, 1024**2)
            require(exact(original, offset, amount) == exact(target, offset, amount))
        for source, output in zip(before.members, after.members, strict=True):
            _check(checkpoint)
            left, right = source.state, output.state
            if left == right:
                continue
            path_id = left.path_id
            require(left.class_id == 49 and (path_id in ROWS or path_id == ATLAS))
            require(0 < left.size <= ward26_stock.RECORD_LIMIT and 0 < right.size <= ward26_stock.RECORD_LIMIT)
            prior = exact(original, data_start + left.relative_offset, left.size)
            revised = exact(target, data_start + right.relative_offset, right.size)
            if path_id == ATLAS:
                font = decode_font(prior)
                end = font.image_start + font.image_size
                require(len(prior) == len(revised) and revised[:font.image_start] == prior[:font.image_start]
                        and revised[end:] == prior[end:])
                decode_font(revised)
            else:
                locales.add(authored_locale(prior, revised, ROWS[path_id]))
        require(len(locales) <= 1)
    except (FormatError, GameAssetError, ValueError) as error:
        raise PatchError('ward_27_inline_chat_stock_scope') from error


def write(original, target, sink, item, checkpoint=None, progress=None):
    require(item['name'] == ward26_stock.ASSET)
    checked_stock_scope(original, target, checkpoint)
    return ward26_stock.write(original, target, sink, item, checkpoint, progress)
