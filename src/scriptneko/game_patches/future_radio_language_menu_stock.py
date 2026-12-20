# SPDX-License-Identifier: GPL-3.0-only
"""Guarded stock-only builder route for the exact Future Radio language menu."""

from hashlib import sha256
from io import BytesIO

from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import FormatError, GameAssetError

from plugins.vn_future_radio_language_menu import language_menu_ui as ui


OWNER = 'profile_future_radio_language_menu'
PROFILE = (OWNER + ':steam-2156620-four-language-selector-labels', '1.0.0')
SOURCE = 'The Future Radio and the Artificial Pigeons_Data/level0'
PIN = {'size': 875_944, 'sha256': '5839e8d6f1afca2dd92e6c85bc747b7f0b81d89acd201bc498d3a27a6b9605ba'}


def selected(profile, plan, extras):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    rows = plan['files']
    if extras or len(rows) != 1:
        raise PatchError('invalid_outputs')
    row = rows[0]
    if (row['name'], row['path'], row['size'], row['sha256']) != (SOURCE, SOURCE, PIN['size'], PIN['sha256']):
        raise PatchError('source_changed')
    return True


def validate(original, target, item):
    if (item['name'], item['path'], item['original']) != (SOURCE, SOURCE, PIN):
        raise PatchError('invalid_outputs')
    archive = ui.FutureRadioLanguageMenuArchive()
    try:
        before = archive.inspect(original, ui.CONFIG)
        after = archive.inspect(target, ui.CONFIG)
        selected_objects = {}
        for member in after.members:
            raw = archive.read(target, after.state, member.state)
            first = archive.read(original, before.state, before.member(member.key).state)
            if raw != first:
                selected_objects[member.key] = BytesIO(raw)
        if not selected_objects:
            raise PatchError('invalid_outputs')
        with BytesIO() as canonical:
            archive.rebuild(original, before, selected_objects, canonical, ui.CONFIG)
            target.seek(0)
            revised = target.read(item['output']['size'] + 1)
            if (len(revised) != item['output']['size'] or sha256(revised).hexdigest() != item['output']['sha256']
                    or canonical.getbuffer() != revised):
                raise PatchError('output_changed')
    except (GameAssetError, FormatError) as error:
        raise PatchError('invalid_outputs') from error
    old, new = before.state.state, after.state.state
    records = {row.path_id: row for row in old.records}
    updated = frozenset(ui.BY_NAME[name][0] for name in selected_objects)
    spans = sorted(((old.data_offset + records[entry.path_id].relative_offset,
                     new.data_offset + entry.relative_offset, entry.size)
                    for entry in new.records if entry.size and entry.path_id not in updated), key=lambda row: row[1])
    copies = []
    for source, destination, size in spans:
        if copies and copies[-1][0] + copies[-1][2] == source and copies[-1][1] + copies[-1][2] == destination:
            a, b, previous = copies.pop()
            copies.append((a, b, previous + size))
        else:
            copies.append((source, destination, size))
    return tuple(copies)


def write(item, original, target, destination, checkpoint):
    copies = validate(original, target, item)
    result = encode(original, target, destination, PIN['size'], item['output']['size'], copies, checkpoint)
    if (result['literal_bytes'] != 0 or result['original_sha256'] != PIN['sha256']
            or result['output_sha256'] != item['output']['sha256']):
        raise PatchError('output_changed')
    return result
