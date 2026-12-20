# SPDX-License-Identifier: GPL-3.0-only
"""Exclude literal payloads from the exact optional Tokyo Dark PNG recipe."""

from hashlib import sha256

from plugins.resource_tokyo_dark_short_png import resize_png_provider as provider
from scriptneko.game_patches import short_resize_stock_delta as resize, short_stock_delta as equal
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_tokyo_dark_short_png:en-windows-native-short-png-previews', '1.13.0')


def applies(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def select(profile, name, path, original, revised):
    if not applies(profile):
        raise PatchError('invalid_outputs')
    if original == revised:
        return None
    row = provider.roster().get(name)
    if row is None or name != path or original != {'size': row[0], 'sha256': row[1]}:
        raise PatchError('source_changed')
    before, after = original['size'], revised['size']
    if before == after and 0 < after <= provider.native.fixed.MAX_NATIVE_BYTES:
        return equal.ALGORITHM
    if row[3] == 'resize' and resize.valid_sizes(before, after):
        return resize.ALGORITHM
    raise PatchError('limit')


def needs_resize(profile, plan, outputs):
    required = False
    for row in plan['files']:
        name = row['name']
        original = {key: row[key] for key in ('size', 'sha256')}
        target = {key: outputs[name][key] for key in ('size', 'sha256')}
        required |= select(profile, name, row['path'], original, target) == resize.ALGORITHM
    return required


def write(profile, row, original, target, stream, checkpoint, progress):
    before, after = row['original'], row['output']
    algorithm = select(profile, row['name'], row['path'], before, after)
    if not algorithm or algorithm != row['payload']['algorithm']:
        raise PatchError('invalid_outputs')
    check = checkpoint or (lambda: None)
    check()
    baseline, revised = original.read(before['size'] + 1), target.read(after['size'] + 1)
    if {'size': len(baseline), 'sha256': sha256(baseline).hexdigest()} != before:
        raise PatchError('source_changed')
    if {'size': len(revised), 'sha256': sha256(revised).hexdigest()} != after:
        raise PatchError('output_changed')
    try:
        provider.check_original(baseline, provider.roster()[row['name']])
        mode = provider.roster()[row['name']][3]
        validator = provider.palette_png if mode == 'palette' else provider.native
        # The plugin only certifies the PNG layout. The host chooses the
        # matching encoder from its own supported transports.
        transport = validator.transport(baseline, revised)
    except ValueError as error:
        raise PatchError('invalid_outputs') from error
    actual = {'equal': equal, 'resize': resize}.get(transport)
    if actual is None or actual.ALGORITHM != algorithm:
        raise PatchError('invalid_outputs')
    encoded = actual.encode(baseline, revised)
    if stream.write(encoded) != len(encoded):
        raise PatchError('invalid_outputs')
    check()
    if progress:
        progress(after['size'])
    return {'original_sha256': before['sha256'], 'output_sha256': after['sha256'], 'literal_bytes': 0}
