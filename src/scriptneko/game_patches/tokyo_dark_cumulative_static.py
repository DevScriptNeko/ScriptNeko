# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only delivery of the exact Tokyo Dark English static profile."""

from hashlib import sha256

from plugins.resource_tokyo_dark_long_png import long_png_stock
from plugins.resource_tokyo_dark_short_png import resize_png_provider
from . import delta, midblock_window, norco_full_stock_delta, short_stock_delta
from . import tokyo_dark_resize_png_stock, tokyo_dark_short_png_delta, tokyo_dark_text_stock_delta
from .delta_shifted_xor import exact
from .errors import PatchError


PROFILE = ('profile_tokyo_dark_static:en-windows-cumulative-stock-static', '1.14.0')
FIXED = {'profile_id': 'profile_tokyo_dark_combined:en-windows-audited-short-png-previews', 'version': '1.11.0'}
RESIZE = dict(zip(('profile_id', 'version'), tokyo_dark_resize_png_stock.PROFILE))
TEXT_PINS = {'package.nw/data.js': (15598563, 'd7f84a1b27a954266a0e8e094cd1adcdfe28dc6448d711e13b7485bd7aaad1a1'), 'package.nw/c2runtime.js': (1912263, 'c159d8610b96c25d76ac752acd5466aba8814083cec3690dc71866f8474a9fcc'), 'package.nw/english.xml': (867917, 'f37e0b621070b2502cad57d911478e3a7bd062dda6a7cdd7d7bda18ce718f526')}
LOADER = 'package.nw/c2runtime.js'


def identity(name, path, original):
    if name != path:
        raise PatchError('invalid_outputs')
    if name in TEXT_PINS:
        mode, row = 'text', TEXT_PINS[name]
    elif name in tokyo_dark_short_png_delta.slots(FIXED):
        mode, row = 'fixed', tokyo_dark_short_png_delta.slots(FIXED)[name]
    elif name in resize_png_provider.roster():
        mode, row = 'resized', resize_png_provider.roster()[name]
    elif name in long_png_stock.roster():
        mode, row = 'long', long_png_stock.roster()[name]
    else:
        raise PatchError('invalid_outputs')
    if original != {'size': row[0], 'sha256': row[1]}:
        raise PatchError('source_changed')
    return mode


def selected(profile, plan, extras):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    names = set()
    if extras:
        raise PatchError('invalid_outputs')
    for row in plan['files']:
        name = row['name']
        identity(name, row['path'], {key: row[key] for key in ('size', 'sha256')})
        if name in names:
            raise PatchError('invalid_outputs')
        names.add(name)
    if names & TEXT_PINS.keys() and not TEXT_PINS.keys() <= names:
        raise PatchError('invalid_outputs')
    return True


def algorithm(name, path, original, revised):
    mode = identity(name, path, original)
    if original == revised:
        return None
    if name == LOADER:
        raise PatchError('invalid_outputs')
    if mode == 'fixed':
        if original['size'] != revised['size']:
            raise PatchError('invalid_outputs')
        return short_stock_delta.ALGORITHM
    if mode == 'resized':
        return tokyo_dark_resize_png_stock.select(RESIZE, name, path, original, revised)
    geometry = long_png_stock.geometry(original['size'], revised['size'])
    if not geometry or mode == 'text' and geometry != 'edge':
        raise PatchError('limit')
    return midblock_window.ALGORITHM if geometry == 'midblock' else delta.ALGORITHM


def write(row, original, target, stream, checkpoint, progress):
    before, after = row['original'], row['output']
    name = row['name']
    if (route := algorithm(name, row['path'], before, after)) != row['payload']['algorithm']:
        raise PatchError('invalid_outputs')
    check = checkpoint or (lambda: None)
    check()
    mode = identity(name, row['path'], before)
    if mode == 'fixed':
        result = tokyo_dark_short_png_delta.write(FIXED, row, original, target, stream)
    elif mode == 'resized':
        return tokyo_dark_resize_png_stock.write(RESIZE, row, original, target, stream, check, progress)
    elif route == midblock_window.ALGORITHM:
        stock = exact(original, 0, before['size'])
        revised = exact(target, 0, after['size'])
        pins = tuple(sha256(raw).hexdigest() for raw in (stock, revised))
        wire = midblock_window.encode(stock, revised)
        if stream.write(wire) != len(wire):
            raise PatchError('invalid_outputs')
        result = dict(original_sha256=pins[0], output_sha256=pins[1], literal_bytes=0)
    elif long_png_stock.geometry(before['size'], after['size']) == 'balanced':
        result = norco_full_stock_delta.balanced(original, target, stream, before['size'], after['size'], check)
    else:
        result = tokyo_dark_text_stock_delta.write(original, target, stream, name=name, source=before,
                                                        output=after, checkpoint=check)
    if (result['original_sha256'], result['output_sha256'], result['literal_bytes']) != (
            before['sha256'], after['sha256'], 0):
        raise PatchError('output_changed')
    check()
    if progress:
        progress(after['size'])
    return result
