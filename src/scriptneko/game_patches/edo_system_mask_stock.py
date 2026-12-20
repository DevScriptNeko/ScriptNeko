# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only transport for the exact three Edo SYSTEM_LANG FFU resources."""

from hashlib import sha256
from io import BytesIO

from plugins.vn_dwpack.archive import VARIANT, DwPackArchive, directory, member_data
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode
from scriptneko.sdk import GameAssetError


PROFILE = ('profile_hakuoki_edo_font_masks:windows-steam-733340-en-system-lang-font-masks', '1.0.0')
PAC = 'data/SYSTEM_LANG00000.pac'
CPK = 'data/SYSTEM_LANG.cpk'
PINS = {
    PAC: {'size': 25_455_367, 'sha256': 'b722af74e822ddbaf9399fc7d6748dc7d8dbc33525f068f56cc1b1fbe173cacb'},
    CPK: {'size': 116_511, 'sha256': '396faba5339d37f94e0ed83b7fb2a45f59eb6373af74cfdae6153692f0d94d8d'},
}
SLOTS = {299: 'window/font/advfont.ffu', 300: 'window/font/advfont2.ffu', 303: 'window/font/sysfont.ffu'}
ARCHIVE = {'variant': VARIANT}
LIMIT = 48 * 1024**2


def selected(profile, plan, outputs, extras):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    rows = plan['files']
    by_name = {row['name']: row for row in outputs}
    if extras or len(rows) != 2 or {row['name'] for row in rows} != set(PINS) or set(by_name) != set(PINS):
        raise PatchError('invalid_outputs')
    for row in rows:
        pin = PINS.get(row['name'])
        if pin is None or row['name'] != row['path'] or any(row[key] != value for key, value in pin.items()):
            raise PatchError('source_changed')
    if any(by_name[CPK][key] != value for key, value in PINS[CPK].items()):
        raise PatchError('invalid_outputs')
    return True


def mask_only(original, revised, native_layout):
    before_sizes, before = native_layout(original)
    after_sizes, after = native_layout(revised)
    if before_sizes != after_sizes or before != after or len(original) != len(revised):
        return False
    cursor = 0
    for offset, length in sorted((slot[5], slot[6]) for slot in before):
        if original[cursor:offset] != revised[cursor:offset]:
            return False
        cursor = offset + length
    return original[cursor:] == revised[cursor:]


def validate(item, original, target, native_layout, checkpoint):
    if (item['name'], item['path'], item['original']) != (PAC, PAC, PINS[PAC]):
        raise PatchError('invalid_outputs')
    expected = item['output']
    if not PINS[PAC]['size'] < expected['size'] <= LIMIT or target.seek(0, 2) != expected['size']:
        raise PatchError('invalid_outputs')
    codec = DwPackArchive()
    try:
        before, _, _ = directory(original)
        after, _, _ = directory(target)
        if len(before) != 306 or len(after) != len(before):
            raise PatchError('invalid_outputs')
        replacements = {}
        spans = []
        cursor = 0
        for i, (old, new) in enumerate(zip(before, after, strict=True)):
            checkpoint()
            if old.name != new.name or old.expanded != new.expanded or old.compressed != new.compressed:
                raise PatchError('invalid_outputs')
            if old == new:
                continue
            if SLOTS.get(i) != old.name or new.offset < PINS[PAC]['size']:
                raise PatchError('invalid_outputs')
            source, edited = member_data(original, old), member_data(target, new)
            if source == edited or not mask_only(source, edited, native_layout):
                raise PatchError('invalid_outputs')
            replacements[f'member-{i:05d}'] = BytesIO(edited)
            spans.append((cursor, cursor, old.record - cursor))
            cursor = old.record + 16
        if not replacements:
            raise PatchError('invalid_outputs')
        spans.append((cursor, cursor, PINS[PAC]['size'] - cursor))
        with BytesIO() as canonical:
            codec.rebuild(original, codec.inspect(original, ARCHIVE), replacements, canonical, ARCHIVE)
            target.seek(0)
            rebuilt = target.read(expected['size'] + 1)
            if (len(rebuilt) != expected['size'] or sha256(rebuilt).hexdigest() != expected['sha256']
                    or canonical.getbuffer() != rebuilt):
                raise PatchError('output_changed')
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    return spans


def write(item, original, target, output, checkpoint):
    from plugins.vn_hakuoki_ffu.font_mask_atlas import layout

    spans = validate(item, original, target, layout, checkpoint)
    result = encode(original, target, output, PINS[PAC]['size'], item['output']['size'], spans, checkpoint)
    if (result['literal_bytes'] or result['original_sha256'] != PINS[PAC]['sha256']
            or result['output_sha256'] != item['output']['sha256']):
        raise PatchError('output_changed')
    return result
