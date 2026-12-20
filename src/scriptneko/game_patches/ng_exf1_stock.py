# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only patch transport for the exact NG font-alpha scope."""

from io import BytesIO

from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError

from plugins.vn_spirit_hunter_ng_fonts import ng_exf1 as native


PROFILES = {('profile_spirit_hunter_ng_fonts:windows-1100430-en-verified-alpha-masks', '1.0.1'): 'System.bra', ('profile_spirit_hunter_ng_fonts:windows-1100430-ja-verified-alpha-masks', '1.0.1'): 'SystemJP.bra'}


def selected(profile, plan, extras):
    identity = (profile.get('profile_id'), profile.get('version'))
    name = PROFILES.get(identity)
    if name is None:
        return False
    rows = plan['files']
    if extras or len(rows) != 1:
        raise PatchError('invalid_outputs')
    row = rows[0]
    size, pin = native.CARRIERS[name]
    if (row['name'], row['path'], row['size'], row['sha256']) != (name, name, size, pin):
        raise PatchError('source_changed')
    return True


def verify_native(item, original, target, checkpoint):
    name = item['name']
    size, pin = native.CARRIERS[name]
    if item['path'] != name or item['original'] != {'size': size, 'sha256': pin}:
        raise PatchError('invalid_outputs')
    try:
        old, eligible = native.selected(original, name)
        new, next_eligible = native.selected(target, name)
        if old.digest.hex() != pin or new.digest.hex() != item['output']['sha256'] or native.bra.length(target) != item['output']['size']:
            raise PatchError('source_changed')
        if [(entry.name, entry.key) for entry in old.entries] != [(entry.name, entry.key) for entry in new.entries]:
            raise PatchError('invalid_outputs')
        updates = {}
        for member, descriptor in native.FONTS[name].items():
            checkpoint()
            source_font = native.bra.body(original, eligible[member])
            target_font = native.bra.body(target, next_eligible[member])
            native.test_font(source_font, descriptor)
            native.test_font(target_font, descriptor)
            if target_font != source_font:
                updates[eligible[member].key] = target_font
        if not updates:
            raise PatchError('invalid_outputs')
        with BytesIO() as canonical:
            native.bra.rebuild(original, old, updates, canonical, system=True)
            if native.bra.index(canonical, system=True) != new:
                raise PatchError('output_changed')
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    runs = sorted((before.offset, after.offset, native.bra.MEMBER.size + before.packed)
                  for before, after in zip(old.entries, new.entries, strict=True) if before.key not in updates)
    copies = []
    for source, destination, count in runs:
        if copies and copies[-1][0] + copies[-1][2] == source and copies[-1][1] + copies[-1][2] == destination:
            previous = copies.pop()
            copies.append((previous[0], previous[1], previous[2] + count))
        else:
            copies.append((source, destination, count))
    return tuple(copies), updates.keys()


def write(item, original, target, output, checkpoint):
    copies, _ = verify_native(item, original, target, checkpoint)
    result = encode(original, target, output, item['original']['size'], item['output']['size'], copies, checkpoint)
    if (result['literal_bytes'] != 0 or result['original_sha256'] != item['original']['sha256']
            or result['output_sha256'] != item['output']['sha256']):
        raise PatchError('output_changed')
    return result
