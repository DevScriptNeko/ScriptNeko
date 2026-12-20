# SPDX-License-Identifier: GPL-3.0-only
"""Limit the Ward compound-chat installer to 85 authored rows and the FIMG atlas."""

from plugins.vn_unity_container.grasshopper_message import CONTROLS, FIELDS, GrasshopperMessageTable, locale_envelope
from plugins.vn_unity_container.serialized import SerializedArchiveCodec
from plugins.vn_unity_container.ward_fimg import decode as decode_font
from scriptneko.game_patches import ward26_stock, ward27_stock
from scriptneko.game_patches.delta import _check
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError

from plugins.vn_unity_container.grasshopper_message import sender_spans, enclosed_parts
from scriptneko.game_patches import ward28_stock


PROFILE = ('profile_the_25th_ward:windows-steam-native-enclosed-sender-lines', '2.9.0')
ENCLOSED = {1074: {'P02_EV03_062': {'en': {'labels': 'dd44db2667f1e01dcec26c78b42ab1c54b71b3e34f5717069b2f346c8acf2a1d', 'metadata': 0}, 'ja': {'labels': '6243ad8cf8930635e58c53edb48693bea35e71697642855e409a2215ef3839dc', 'metadata': 0}}, 'P02_EV03_064': {'en': {'labels': 'dd44db2667f1e01dcec26c78b42ab1c54b71b3e34f5717069b2f346c8acf2a1d', 'metadata': 0}, 'ja': {'labels': '6243ad8cf8930635e58c53edb48693bea35e71697642855e409a2215ef3839dc', 'metadata': 0}}, 'P02_EV03_066': {'en': {'labels': 'dd44db2667f1e01dcec26c78b42ab1c54b71b3e34f5717069b2f346c8acf2a1d', 'metadata': 0}, 'ja': {'labels': '6243ad8cf8930635e58c53edb48693bea35e71697642855e409a2215ef3839dc', 'metadata': 0}}, 'P02_EV03_068': {'en': {'labels': 'dd44db2667f1e01dcec26c78b42ab1c54b71b3e34f5717069b2f346c8acf2a1d', 'metadata': 0}, 'ja': {'labels': '6243ad8cf8930635e58c53edb48693bea35e71697642855e409a2215ef3839dc', 'metadata': 0}}, 'P02_EV03_070': {'en': {'labels': 'dd44db2667f1e01dcec26c78b42ab1c54b71b3e34f5717069b2f346c8acf2a1d', 'metadata': 0}, 'ja': {'labels': '6243ad8cf8930635e58c53edb48693bea35e71697642855e409a2215ef3839dc', 'metadata': 0}}, 'P02_EV03_072': {'en': {'labels': 'dd44db2667f1e01dcec26c78b42ab1c54b71b3e34f5717069b2f346c8acf2a1d', 'metadata': 0}, 'ja': {'labels': '6243ad8cf8930635e58c53edb48693bea35e71697642855e409a2215ef3839dc', 'metadata': 0}}, 'P02_EV03_074': {'en': {'labels': 'dd44db2667f1e01dcec26c78b42ab1c54b71b3e34f5717069b2f346c8acf2a1d', 'metadata': 0}, 'ja': {'labels': '6243ad8cf8930635e58c53edb48693bea35e71697642855e409a2215ef3839dc', 'metadata': 0}}, 'P02_EV03_076': {'en': {'labels': 'dd44db2667f1e01dcec26c78b42ab1c54b71b3e34f5717069b2f346c8acf2a1d', 'metadata': 0}, 'ja': {'labels': '6243ad8cf8930635e58c53edb48693bea35e71697642855e409a2215ef3839dc', 'metadata': 0}}, 'P02_EV04_003': {'en': {'labels': 'fe8cffdac20dec72b5bca5c22ff3ecec34b4fdd2f5e9812a94ca4df98ba740cd', 'metadata': 0}, 'ja': {'labels': 'a3fc38cb55d33f00a0ea41e00d1426625fcdb0554c0470d5f025384af9678ca4', 'metadata': 0}}, 'P02_EV04_038': {'en': {'labels': 'b6184b5295d78295faa0a18f30c55bf024a319faaa157397c47575e93a7ff0f9', 'metadata': 0}, 'ja': {'labels': 'fd6996eb104493229276756387c0ac8a43c83d13a1d6598048a81e1d80e1d2fb', 'metadata': 0}}}, 1086: {'P05_EV05_006': {'en': {'labels': 'b74618337cfc8bc83eae37c9b9ba0cc41e1a04be786d177394379d38447ef5b2', 'metadata': 0}, 'ja': {'labels': '74112f5a263dc0066c6c1eed799ab7b1a63fb6a1707e9f996ca59dcf5fb53428', 'metadata': 0}}}, 1097: {'P01_EV02_009': {'en': {'labels': 'b6184b5295d78295faa0a18f30c55bf024a319faaa157397c47575e93a7ff0f9', 'metadata': 0}, 'ja': {'labels': 'fd6996eb104493229276756387c0ac8a43c83d13a1d6598048a81e1d80e1d2fb', 'metadata': 0}}, 'P01_EV05_015_001': {'en': {'labels': 'edb55c925d282353eb0d2844543efc1991915c9fbadad04a59d00f6de03b78a3', 'metadata': 0}, 'ja': {'labels': '7a0bbd7422f98426983e6aea0a5ee22dd9e7747efaa599de2c21b10d9bbfd46a', 'metadata': 0}}, 'P01_EV05_059': {'en': {'labels': '3f9c32902f92695fa1a15cc327c765f7796af8764b05f0e7a8a9edadfbce5c2e', 'metadata': 3}, 'ja': {'labels': '61c9902665fe07140ecbb5d3fa1085a64e86d5176a25284aee89ca17bdc43116', 'metadata': 3}}, 'P01_EV05_063': {'en': {'labels': 'a82223644b3cf26504dd8d32e00a773442f98a17405d921da828079dcb23f7c6', 'metadata': 0}, 'ja': {'labels': 'ca2819d79fa211fbd18a255d9ef389cbd2dea504c07d8a4f1b68d09d030d9b76', 'metadata': 0}}}}
ROWS = ward28_stock.ROWS


def require(condition):
    if not condition:
        raise PatchError('ward_29_compound_chat_stock_scope')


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


def allowed(pid, unit, locale, before, after):
    key = unit.removeprefix('message-')
    if key in ward27_stock.ROWS[pid]:
        return CONTROLS.findall(before) == CONTROLS.findall(after)
    if key in ROWS[pid]:
        return ward28_stock.same_sender_shape(before, after)
    if key not in ENCLOSED[pid]:
        return False

    def shape(text):
        pieces = []
        cursor = 0
        for start, end, speaker in enclosed_parts(text, ENCLOSED[pid][key][locale]):
            pieces.append((text[cursor:start], speaker, CONTROLS.findall(text[start:end])))
            cursor = end
        return pieces, text[cursor:]

    return shape(before) == shape(after)



def authored_locale(before, after, pid):
    codec = GrasshopperMessageTable()
    admitted = []
    for locale in FIELDS:
        prefix = locale_envelope(locale)
        original = codec.parse(prefix + before, ward27_stock.MESSAGE_CONFIG)
        result = codec.parse(prefix + after, ward27_stock.MESSAGE_CONFIG)
        prior = {unit.key:unit.source for unit in original.units}
        revisions = {unit.key:unit.source for unit in result.units}
        require(prior.keys() == revisions.keys())
        changes = {key:value for key, value in revisions.items() if prior[key] != value}
        if (changes and all(allowed(pid, key, locale, prior[key], value) for key,value in changes.items())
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
                locales.add(authored_locale(original_raw, target_raw, path_id))
        require(len(locales) <= 1)
    except (FormatError, GameAssetError, ValueError) as error:
        raise PatchError('ward_29_compound_chat_stock_scope') from error


def write(original, target, sink, item, checkpoint=None, progress=None):
    require(item['name'] == ward26_stock.ASSET)
    checked_stock_scope(original, target, checkpoint)
    return ward26_stock.write(original, target, sink, item, checkpoint, progress)
