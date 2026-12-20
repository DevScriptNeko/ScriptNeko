# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative transport for the exact EPHEMERAL Windows icon group."""

from plugins.vn_ephemeral_exact_shell.adapter import FILENAME, PROFILE, SIZE, STOCK, preserved_ranges, sha
from scriptneko.sdk import GameAssetError

from .delta_shifted_xor import encode, exact
from .errors import PatchError
from .reader import require


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def validate_plan(profile, plan, extras):
    if not matches(profile):
        return
    rows = plan['files']
    require(not extras and len(rows) == 1 and rows[0]['name'] == rows[0]['path'] == FILENAME, 'invalid_outputs')
    require((rows[0]['size'], rows[0]['sha256']) == (SIZE, STOCK), 'source_changed')


def write(profile, item, original, target, destination, checkpoint):
    require(matches(profile) and item['name'] == item['path'] == FILENAME and item['output']['size'] == SIZE,
            'invalid_outputs')
    require(item['original'] == {'size': SIZE, 'sha256': STOCK}, 'source_changed')
    stock, revised = exact(original, 0, SIZE), exact(target, 0, SIZE)
    require(sha(stock) == STOCK, 'source_changed')
    checkpoint()
    try:
        retained = preserved_ranges(revised)
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    require(stock != revised, 'output_changed')
    facts = encode(original, target, destination, SIZE, SIZE, retained, checkpoint)
    require(facts['original_sha256'] == STOCK and facts['output_sha256'] == item['output']['sha256']
            and facts['literal_bytes'] == 0, 'output_changed')
    return facts
