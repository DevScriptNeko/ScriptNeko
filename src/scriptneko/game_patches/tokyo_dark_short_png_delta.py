# SPDX-License-Identifier: GPL-3.0-only
"""Exact old and audited Tokyo Dark PNG carrier dispatch, reusing the short XOR runtime."""

from hashlib import sha256

from . import short_stock_delta
from .errors import PatchError


def slots(profile):
    identity = (profile.get('profile_id'), profile.get('version'))
    if identity == ('profile_tokyo_dark_combined:en-windows-short-sign-png', '1.10.0'):
        from plugins.vn_tokyo_dark_selected.short_png import STOCK

        return STOCK
    if identity == ('profile_tokyo_dark_combined:en-windows-audited-short-png-previews', '1.11.0'):
        from plugins.vn_tokyo_dark_selected.audited_short_png import stock_slots

        return stock_slots()
    return ()


def applies(profile, name, path):
    return name == path and name in slots(profile)


def write(profile, item, original, target, output):
    from plugins.vn_tokyo_dark_selected import audited_short_png as new, short_png as old

    size, pin, *layout = slots(profile)[item['name']]
    if item['original'] != {'size': size, 'sha256': pin} or item['output']['size'] != size:
        raise PatchError('invalid_outputs')
    before, after = (stream.read(size+1) for stream in (original, target))
    original_hash, output_hash = (sha256(value).hexdigest() for value in (before, after))
    if original_hash != pin or output_hash != item['output']['sha256']:
        raise PatchError('output_changed')
    try:
        if layout:
            new.check_output(before, after, {'format':'png', 'member':item['name']})
        if old.replace_exact(before, after) != after:
            raise PatchError('invalid_outputs')
    except ValueError as error:
        raise PatchError('invalid_outputs') from error
    output.write(short_stock_delta.encode(before, after))
    return dict(original_sha256=original_hash, output_sha256=output_hash, literal_bytes=0)
