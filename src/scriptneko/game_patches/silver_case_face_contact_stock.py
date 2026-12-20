# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-relative patch transport for the exact contact-label supplement."""

import json

from scriptneko.game_patches.delta_shifted_xor import encode, exact
from scriptneko.game_patches.errors import PatchError

PROFILE = ('profile_silver_case_face_names:windows-steam-476650-contact-labels', '1.0.0')
SOURCE = 'TheSilverCase_Data/resources.assets'
SHA = '259bba03121c9be5f2a01501edf4bca975533d70602d3d173ea1b8a800f0a875'

STOCK_BYTES = 1669901012
MAX_APPENDED = 512 * 1024


def require(passes):
    if not passes:
        raise PatchError('output_changed')


def approved_layout(original, target, original_size, output_size):
    require(original_size == STOCK_BYTES and original_size < output_size <= original_size + MAX_APPENDED)
    from plugins.vn_silver_case_face_names.face_contact_archive import CONFIG, SilverCaseFaceNamesArchive
    from plugins.vn_silver_case_face_names.face_contact_names import rebuild

    archive = SilverCaseFaceNamesArchive()
    old, new = [archive.inspect(stream, CONFIG).state for stream in (original, target)]
    old_native, new_native = old.native.state, new.native.state
    begin = old_native.data_offset
    require(new_native.data_offset == begin and old_native.size == original_size and new_native.size == output_size)
    roster = dict(old.keys)
    require(old.keys == new.keys and old.edits_blocked_by_other_routes == new.edits_blocked_by_other_routes)
    labels = {}
    for before, after in zip(json.loads(old.payload), json.loads(new.payload), strict=True):
        require(before['id'] == after['id'])
        labels[before['name']] = after['name']
    original_components, updated_components = dict(old.original), dict(new.original)
    aliases = rebuild(original_components, labels, old.edits_blocked_by_other_routes)
    require(aliases == updated_components)

    header = bytearray(old_native.prefix)
    header[4:8] = new_native.prefix[4:8]
    expected = {path for path in roster if original_components[path] != updated_components[path]}
    touched = set()
    cursor = original_size
    for left, right in zip(old_native.records, new_native.records, strict=True):
        if left == right:
            continue
        require((left.ordinal, left.path_id, left.type_id, left.class_id, left.offset_field, left.size_field) ==
                (right.ordinal, right.path_id, right.type_id, right.class_id, right.offset_field, right.size_field))
        require(left.path_id in expected and left.class_id == 114 and right.size == len(updated_components[left.path_id]))
        touched.add(left.path_id)
        padding = (-(cursor - begin)) % 8
        require(begin + right.relative_offset == cursor + padding)
        require(not padding or not any(exact(target, cursor, padding)))
        cursor += padding + right.size
        for at in (left.offset_field, left.size_field):
            header[at:at + 4] = new_native.prefix[at:at + 4]
    require(touched == expected and bool(touched) and cursor == output_size and new_native.prefix == header)
    return ((begin, begin, original_size - begin),)


def write(original, target, output, *, original_size, output_size, checkpoint=None, progress=None):
    copies = approved_layout(original, target, original_size, output_size)
    result = encode(original, target, output, original_size, output_size, copies, checkpoint or (lambda: None))
    require(result['original_sha256'] == SHA and result['literal_bytes'] == 0)
    if progress:
        progress(output_size)
    return result


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == PROFILE


def validate_plan(profile, plan, extras):
    if not matches(profile):
        return
    if extras or len(plan['files']) != 1:
        raise PatchError('invalid_outputs')
    item, = plan['files']
    if item['name'] != SOURCE or item['path'] != SOURCE or item['size'] != STOCK_BYTES or item['sha256'] != SHA:
        raise PatchError('invalid_outputs')


def write_release(item, original, target, output, checkpoint, report):
    require(item['name'] == item['path'] == SOURCE and item['original'] == {'size': STOCK_BYTES, 'sha256': SHA})
    result = write(original, target, output, original_size=item['original']['size'], output_size=item['output']['size'],
                   checkpoint=checkpoint, progress=report)
    require(result['output_sha256'] == item['output']['sha256'])
    return result
