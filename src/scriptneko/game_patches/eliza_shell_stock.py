# SPDX-License-Identifier: GPL-3.0-only
"""Issue a stock-dependent patch for the exact Eliza Windows launcher RGB."""

from io import BytesIO

from .delta import ALGORITHM
from .delta_fixed_ranges import encode
from .errors import PatchError
from .reader import require

PROFILE = ('profile_eliza_windows_shell:windows-steam-716500-stock-icons', '1.0.0')


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def validate_plan(profile, plan, extras):
    if not matches(profile):
        return
    from plugins.vn_eliza_windows_shell.adapter import EXE_SIZE, STOCK, TITLE

    rows = plan['files']
    require(not extras and len(rows) == 1 and rows[0]['name'] == rows[0]['path'] == TITLE, 'invalid_outputs')
    require((rows[0]['size'], rows[0]['sha256']) == (EXE_SIZE, STOCK), 'source_changed')


def write(profile, item, original, target, destination, checkpoint):
    from plugins.vn_eliza_windows_shell.adapter import EXE_SIZE, STOCK, TITLE, mutable_pixels, read_at, sha, validate_protected
    from scriptneko.sdk import GameAssetError

    require(matches(profile) and item['name'] == item['path'] == TITLE
            and item['output']['size'] == EXE_SIZE and item['payload']['algorithm'] == ALGORITHM, 'invalid_outputs')
    require(item['original'] == {'size': EXE_SIZE, 'sha256': STOCK}, 'source_changed')
    stock, changed = (read_at(stream, 0, EXE_SIZE+1) for stream in (original, target))
    require(sha(stock) == STOCK, 'source_changed')
    require(len(changed) == EXE_SIZE and sha(changed) == item['output']['sha256']
            and changed != stock, 'output_changed')
    try:
        validate_protected(changed)
    except GameAssetError as error:
        raise PatchError('output_changed') from error
    facts = encode(BytesIO(stock), BytesIO(changed), destination, EXE_SIZE, mutable_pixels(),
                   checkpoint or (lambda: None))
    require(facts['original_sha256'] == STOCK and facts['output_sha256'] == item['output']['sha256']
            and facts['literal_bytes'] == 0, 'output_changed')
    return facts
