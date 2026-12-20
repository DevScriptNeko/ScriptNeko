# SPDX-License-Identifier: GPL-3.0-only
"""Exact-profile stock-relative transport for the combined Root Double text."""
from io import BytesIO

from scriptneko.game_patches import delta
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.reader import require

from plugins.vn_yeti_regista_complete_text import combined_sn_sdk as combined, sn_repack_policy, sn_text
from . import root_double_base_sn_stock as sn_stock


PROFILE = (combined.PROFILE, combined.VERSION)
NAME = sn_stock.NAME


def owns(profile):
    return profile.get('profile_id') == PROFILE[0]


def approved(profile, source, original, output):
    require(owns(profile) and profile.get('version') == PROFILE[1]
            and source.get('name') == source.get('path') == NAME, 'invalid_outputs')
    require(original == dict(size=sn_stock.STOCK_BYTES, sha256=sn_text.STOCK), 'source_changed')
    require(delta.BLOCK <= output['size'] <= sn_repack_policy.MAX_PACKED, 'invalid_outputs')
    return delta.ALGORITHM


def canonical_plan(original, output, checkpoint):
    before = sn_text.scenes(sn_text.lzss.unpack(original))
    after = sn_text.scenes(sn_text.lzss.unpack(output))
    require(before[-1] == after[-1], 'output_changed')
    changed = 0
    for stock, revised in zip(before[:-1], after[:-1], strict=True):
        if stock == revised:
            continue
        checkpoint()
        original_units = {key: (text, speaker) for key, text, speaker in combined.scene_units(stock)}
        new_units = {key: (text, speaker) for key, text, speaker in combined.scene_units(revised)}
        require(original_units.keys() == new_units.keys()
                and all(speaker == new_units[key][1] for key, (_, speaker) in original_units.items()),
                'output_changed')
        edits = {key: text for key, (text, _) in new_units.items() if text != original_units[key][0]}
        require(edits and combined.patch(stock, edits) == revised, 'output_changed')
        changed += len(edits)
    require(changed > 0, 'output_changed')
    checkpoint()
    canonical, spans = sn_repack_policy.build(original, before, after)
    require(canonical == output, 'output_changed')
    return changed, spans or sn_stock.stock_copies(original, output)


def write(profile, item, original, target, destination, checkpoint):
    algorithm = approved(profile, item, item['original'], item['output'])
    require(item['payload']['algorithm'] == algorithm, 'invalid_outputs')
    old = sn_stock.read_checked(original, item['original'])
    new = sn_stock.read_checked(target, item['output'])
    _, plan = canonical_plan(old, new, checkpoint)
    result = encode(BytesIO(old), BytesIO(new), destination, len(old), len(new), plan, checkpoint)
    require(result['original_sha256'] == item['original']['sha256']
            and result['output_sha256'] == item['output']['sha256']
            and result['literal_bytes'] == 0, 'output_changed')
    return result
