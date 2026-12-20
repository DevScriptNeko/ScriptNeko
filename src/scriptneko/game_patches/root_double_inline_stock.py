# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for qualified Root Double 1.3–1.7 text."""
from io import BytesIO

from . import delta, root_double_base_sn_stock as core, root_double_graphics_stock as graphics
from .delta_shifted_xor import encode
from .reader import require

from plugins.vn_yeti_regista_inline_text import inline_sn_sdk as codec
from plugins.vn_yeti_regista_complete_text import sn_text


PROFILE = codec.PROFILE
ACTOR_PROFILE = ('profile_root_double_native:windows-steam-438130-en-full-static-art-and-exact-rare-actors', '1.4.0')
VOICE_PROFILE = ('profile_root_double_native:windows-steam-438130-en-full-static-art-and-source-labels', '1.5.0')
DISPLAY_PROFILE = ('profile_root_double_native:windows-steam-438130-en-display-channels-and-static-art', '1.6.0')
PAIRED_PROFILE = ('profile_root_double_native:windows-steam-438130-en-paired-display-and-static-art', '1.7.0')
NAMES = {core.NAME} | graphics.CPK.keys() | graphics.FONT.keys()
GRAPHIC_ROUTE = {'profile_id': graphics.PROFILE[0], 'version': graphics.PROFILE[1]}


def owns(profile):
    return profile.get('profile_id') in (PROFILE[0], ACTOR_PROFILE[0], VOICE_PROFILE[0], DISPLAY_PROFILE[0], PAIRED_PROFILE[0])


def approved(profile, source, original, target):
    identity = (profile.get('profile_id'), profile.get('version'))
    name = source.get('name')
    require(identity in (PROFILE, ACTOR_PROFILE, VOICE_PROFILE, DISPLAY_PROFILE, PAIRED_PROFILE) and name in NAMES and name == source.get('path'), 'invalid_outputs')
    if name != core.NAME:
        return graphics.approved(name, original, target)
    require(original == {'size': core.STOCK_BYTES, 'sha256': sn_text.STOCK}, 'source_changed')
    require(delta.BLOCK <= target['size'] <= codec.sn_repack_policy.MAX_PACKED, 'invalid_outputs')
    return delta.ALGORITHM


def canonical_plan(original, output, checkpoint, adapter=codec):
    old = sn_text.scenes(sn_text.lzss.unpack(original))
    new = sn_text.scenes(sn_text.lzss.unpack(output))
    require(old[-1] == new[-1], 'output_changed')
    edits = 0
    for before, after in zip(old[:-1], new[:-1], strict=True):
        if before == after:
            continue
        checkpoint()
        original_fields = {item.key: (item.text, item.speaker) for item in adapter.fields(before)}
        changed_fields = {item.key: (item.text, item.speaker) for item in adapter.fields(after)}
        require(original_fields.keys() == changed_fields.keys()
                and all(original_fields[key][1] == speaker for key, (_, speaker) in changed_fields.items()), 'output_changed')
        values = {key: value for key, (value, _) in changed_fields.items() if value != original_fields[key][0]}
        require(values and adapter.patch(before, values) == after, 'output_changed')
        edits += len(values)
    require(edits > 0, 'output_changed')
    checkpoint()
    canonical, spans = codec.sn_repack_policy.build(original, old, new)
    require(canonical == output, 'output_changed')
    return spans or core.stock_copies(original, output)


def write(profile, row, original, target, destination, checkpoint, progress):
    algorithm = approved(profile, row, row['original'], row['output'])
    require(row['payload']['algorithm'] == algorithm == delta.ALGORITHM, 'invalid_outputs')
    if row['name'] != core.NAME:
        return graphics.write(GRAPHIC_ROUTE, row, original, target, destination, checkpoint, progress)
    old = core.read_checked(original, row['original'])
    new = core.read_checked(target, row['output'])
    if profile['profile_id'] in (DISPLAY_PROFILE[0], PAIRED_PROFILE[0]):
        from plugins.vn_yeti_regista_voice86 import display as adapter
    elif profile['profile_id'] == VOICE_PROFILE[0]:
        from plugins.vn_yeti_regista_voice86 import voice86 as adapter
    else:
        adapter = codec
    spans = canonical_plan(old, new, checkpoint, adapter)
    result = encode(BytesIO(old), BytesIO(new), destination, len(old), len(new), spans, checkpoint)
    require(result['original_sha256'] == row['original']['sha256']
            and result['output_sha256'] == row['output']['sha256']
            and result['literal_bytes'] == 0, 'output_changed')
    progress(row['output']['size'])
    return result
