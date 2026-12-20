# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for the four exact Death Mark EXF1 font carriers."""

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError

PROFILE = ('profile_death_mark_pc:steam-980830-exf1-font-masks', '1.3.0')
FONT_STOCK = {
    'resource/fontdata_fontdata01.exp': (
        12405485, 'c8ce2f597c7a26a9f8a122baeab558e0293191a948581c29a62e554d079bdd61',
        ((273696, 274308), (454345, 455705), (2705891, 2707451)),
    ),
    'resource/fontdata_fontdata01_en.exp': (
        12395970, '3364f6d3a0bcd2dce5fbe7d64a052c64a603c3b585cfc844ad51e545263e1471',
        ((271692, 272460), (446734, 448094), (2696376, 2697936)),
    ),
    'resource/fontdata_fontdata02.exp': (
        7310377, '2740a92ca309cbf5736445f9caa4047642313b077013900ff8cdb7c018b3dbe6',
        ((267556, 267920), (374325, 375131), (1679821, 1680751)),
    ),
    'resource/fontdata_fontdata02_en.exp': (
        7306703, 'fd13b0fe83f6b94e048819142da90dc95ffbb65b51061a80287cffd9edcb8a05',
        ((266229, 266685), (369104, 369910), (1676147, 1677077)),
    ),
}


def selected(profile, plan, extras):
    if (profile['profile_id'], profile['version']) != PROFILE:
        return False
    files = plan['files']
    if extras or len(files) != len(FONT_STOCK) or {item['name'] for item in files} != FONT_STOCK.keys():
        raise PatchError('invalid_outputs')
    for item in files:
        name = item['name']
        size, digest, _ = FONT_STOCK[name]
        if item['path'] != name or item['size'] != size or item['sha256'] != digest:
            raise PatchError('source_changed')
    return True


def write(item, original, target, output, checkpoint):
    name = item['name']
    size, digest, masks = FONT_STOCK[name]
    if (item['path'] != name or item['original'] != {'size': size, 'sha256': digest}
            or item['output']['size'] != size):
        raise PatchError('invalid_outputs')
    copy_ranges = []
    previous = 0
    for first, last in (*masks, (size, size)):
        copy_ranges.append((previous, previous, first - previous))
        previous = last
    # The existing encoder refuses any differing byte in these spans. Only
    # the selected masks are outside them, and no literal opcode is emitted.
    result = encode(original, target, output, size, size, tuple(copy_ranges), checkpoint)
    if result['original_sha256'] != digest or result['output_sha256'] != item['output']['sha256']:
        raise PatchError('source_changed')
    return result
