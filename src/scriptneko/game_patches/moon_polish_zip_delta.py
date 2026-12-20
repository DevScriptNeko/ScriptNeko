# SPDX-License-Identifier: GPL-3.0-only
"""Verify the exact plain To the Moon Polish archive and emit a stock-only delta."""
from hashlib import sha256

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba


PROFILE = ('profile_moon_locales:windows-pl-stock-compact-v1', '1.1.0')
INPUT = 'lang.dat'


def applies(profile, item):
    return ((profile.get('profile_id'), profile.get('version')) == PROFILE
            and item['name'] == item['path'] == INPUT)


def validate_dialogue(stock, revised):
    from plugins.vn_moon_locale.dialogue import MoonDialogue, VARIANT

    codec = MoonDialogue()
    config = {'variant': VARIANT}
    before = codec.parse(stock, config)
    after = codec.parse(revised, config)
    edits = {}
    for original, changed in zip(before.units, after.units, strict=True):
        require((original.key, original.speaker) == (changed.key, changed.speaker), 'invalid_outputs')
        if changed.source != original.source:
            edits[original.key] = changed.source
    require(bool(edits) and codec.render(before, edits, config) == revised, 'invalid_outputs')


def extents(stock, revised, checkpoint):
    from plugins.vn_moon_locale import raw_zip
    from plugins.vn_moon_locale.compact_zip import DIALOGUE, admitted
    from plugins.vn_moon_locale.zip_locale import archive, body

    previous, _, _ = raw_zip.layout(stock)
    current, _, _ = raw_zip.layout(revised)
    require(tuple(row.name for row in previous) == tuple(row.name for row in current), 'invalid_outputs')
    changes = {}
    with archive(stock) as (original, _), archive(revised) as (edited, _):
        for before, after in zip(previous, current, strict=True):
            checkpoint()
            if stock[before.local_at:before.end] == revised[after.local_at:after.end]:
                continue
            require(admitted(before.name), 'invalid_outputs')
            path = before.name
            payload = body(edited, edited.getinfo(path))
            old = body(original, original.getinfo(path))
            require(old != payload, 'invalid_outputs')
            if path == DIALOGUE:
                validate_dialogue(old, payload)
            else:
                decode_png_rgba(payload)
            changes[path] = payload
    require(bool(changes) and raw_zip.rebuild(stock, changes) == revised, 'invalid_outputs')
    return raw_zip.preserved_spans(stock, revised)


def write(item, original, target, output, checkpoint):
    from plugins.vn_moon_locale.compact_zip import SIZE, STOCK
    from plugins.vn_moon_locale.zip_locale import MAX_SOURCE, bounded_bytes

    require(item['original'] == {'size': SIZE, 'sha256': STOCK}, 'source_changed')
    source = bounded_bytes(original, SIZE)
    require(len(source) == SIZE and sha256(source).hexdigest() == STOCK, 'source_changed')
    try:
        revised = bounded_bytes(target, MAX_SOURCE)
        expect = item['output']
        require(len(revised) == expect['size'] and sha256(revised).hexdigest() == expect['sha256'], 'output_changed')
        spans = extents(source, revised, checkpoint)
    except (ValueError, FormatError, GameAssetError) as error:
        raise PatchError('invalid_outputs') from error
    result = encode(original, target, output, len(source), len(revised), spans, checkpoint)
    require(result['original_sha256'] == STOCK and result['output_sha256'] == expect['sha256']
            and result['literal_bytes'] == 0, 'invalid_outputs')
    return result
