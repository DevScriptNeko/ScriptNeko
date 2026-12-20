# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative packaging for the consolidated Fureraba ARC20 recipe."""

from fnmatch import fnmatchcase
from hashlib import sha256
import json
from pathlib import Path

from scriptneko.game_patches import arc20_stock_delta, delta, midblock_window, short_resize_stock_delta
from scriptneko.game_patches.delta_shifted_xor import exact
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.norco_full_stock_delta import balanced


PROFILE = ('profile_fureraba_localization:windows-steam-822760-full-story-choices-labels-and-cbg1', '1.15.0')
SHORT_SOURCE = 'Archive/data01200.arc'
SIGNATURES = {'vn_bgi:arc20-dsc1': b'DSC FORMAT 1.00\x00',
              'vn_bgi:arc20-cbg1': b'CompressedBG___\x00'}
SCOPE = json.loads(Path(__file__).with_name('fureraba_static_delta_scope.json').read_bytes())


CAPTION_PROFILE = ('profile_fureraba_localization:windows-steam-822760-static-en-and-window-caption', '1.19.0')
CAPTION_SOURCE = 'Archive/data01300.arc'
CAPTION_SCOPE = {'sha256': '6b67dd8c09616e58cec08cf3e99c02321232779d315a4f35555be08c18658aa2', 'size': 16591, 'codec': 'vn_bgi:arc20-dsc1',
                 'rules': (('setup', ()),)}


def caption_profile(profile):
    return (profile.get('profile_id'), profile.get('version')) == CAPTION_PROFILE


def source_scope(name):
    return CAPTION_SCOPE if name == CAPTION_SOURCE else SCOPE.get(name)


def matches(profile):
    identity = profile.get('profile_id'), profile.get('version')
    return identity in (PROFILE, CAPTION_PROFILE, ('profile_fureraba_localization:windows-steam-822760-locked-menu-separator', '1.17.0'))


def validate_plan(profile, plan):
    if not matches(profile):
        return False
    files = plan['files']
    names = {row['name'] for row in files}
    allowed = {*SCOPE, CAPTION_SOURCE} if caption_profile(profile) else set(SCOPE)
    complete = names == allowed if not caption_profile(profile) else bool(names) and names <= allowed
    if len(names) != len(files) or not complete:
        raise PatchError('source_changed')
    for row in files:
        if row['name'] != row['path'] or evidence(row) != evidence(source_scope(row['name'])):
            raise PatchError('source_changed')
    return True


def evidence(row):
    return {key: row[key] for key in ('sha256', 'size')}


def algorithm(name, original, output):
    scope = source_scope(name)
    if scope is None or original != evidence(scope):
        raise PatchError('source_changed')
    if original == output:
        return delta.ALGORITHM
    old, new = original['size'], output['size']
    if type(new) is not int or not old < new <= delta.MAX_BYTES:
        raise PatchError('invalid_outputs')
    if name in (SHORT_SOURCE, CAPTION_SOURCE):
        if not short_resize_stock_delta.valid_sizes(old, new):
            raise PatchError('limit')
        return short_resize_stock_delta.ALGORITHM
    if midblock_window.valid_sizes(old, new):
        return midblock_window.ALGORITHM
    return delta.ALGORITHM


def member_allowed(rules, raw):
    try:
        name = raw.split(b'\x00', 1)[0].decode('cp932')
    except UnicodeDecodeError:
        return False
    return any(fnmatchcase(name, pattern) and not any(fnmatchcase(name, skip) for skip in excludes)
               for pattern, excludes in rules)


def same_signature(signature, original, target, old_at, old_size, new_at, new_size):
    size = len(signature)
    if min(old_size, new_size) < size or exact(original, old_at, size) != signature:
        raise PatchError('invalid_outputs')
    if exact(target, new_at, size) != signature:
        raise PatchError('output_changed')
    return size


def short_payload(original, target, sink, before, after, scope, checkpoint):
    old_size, new_size = before['size'], after['size']
    read_stock = exact(original, 0, old_size)
    revised = exact(target, 0, new_size)
    if original.seek(0, 2) != old_size or sha256(read_stock).hexdigest() != before['sha256']:
        raise PatchError('source_changed')
    if target.seek(0, 2) != new_size or sha256(revised).hexdigest() != after['sha256']:
        raise PatchError('output_changed')
    old_members = arc20_stock_delta.directory(original, old_size)
    new_members = arc20_stock_delta.directory(target, new_size)
    if len(old_members) != len(new_members):
        raise PatchError('invalid_outputs')
    addr, header, row_size = arc20_stock_delta.ADDRESS, arc20_stock_delta.HEADER, arc20_stock_delta.WIRE
    allowed = []
    for ordinal, ((a, old_at, previous), (b, new_at, replacement)) in enumerate(zip(old_members, new_members, strict=True)):
        if a == b:
            continue
        if (a[:addr] != b[:addr] or a[addr + 8:] != b[addr + 8:] or new_at != old_size
                or new_at + replacement != new_size or not member_allowed(scope['rules'], a[:addr])):
            raise PatchError('invalid_outputs')
        same_signature(SIGNATURES[scope['codec']], original, target, old_at, previous, new_at, replacement)
        if scope is CAPTION_SCOPE:
            from plugins.vn_bgi.fureraba_window_caption import verify_native_change
            from scriptneko.sdk import FormatError

            try:
                valid = verify_native_change(read_stock[old_at:old_at + previous],
                                             revised[new_at:new_at + replacement])
            except FormatError as error:
                raise PatchError('invalid_outputs') from error
            if not valid:
                raise PatchError('invalid_outputs')
        allowed.append(header + ordinal * row_size + addr)
    if len(allowed) != 1:
        raise PatchError('invalid_outputs')
    position, = allowed
    if revised[:position] != read_stock[:position] or revised[position + 8:old_size] != read_stock[position + 8:]:
        raise PatchError('output_changed')
    checkpoint()
    payload = short_resize_stock_delta.encode(read_stock, revised)
    if sink.write(payload) != len(payload):
        raise PatchError('invalid_outputs')
    return {'original_sha256': before['sha256'], 'output_sha256': after['sha256'], 'literal_bytes': 0}


def write(item, original, target, sink, checkpoint=None, progress=None):
    name, before, after = item['name'], item['original'], item['output']
    if name != item['path'] or algorithm(name, before, after) != item['payload']['algorithm']:
        raise PatchError('invalid_outputs')
    checkpoint = checkpoint or (lambda: None)
    scope = source_scope(name)
    if name in (SHORT_SOURCE, CAPTION_SOURCE):
        result = short_payload(original, target, sink, before, after, scope, checkpoint)
        if progress:
            progress(after['size'])
        return result
    signature = SIGNATURES[scope['codec']]
    known_member = lambda _ordinal, raw: member_allowed(scope['rules'], raw)
    prefix = lambda source, revised, _ordinal, a, n, b, m: same_signature(signature, source, revised, a, n, b, m)
    old, new = before['size'], after['size']
    needs_balanced_windows = old < 2 * delta.BLOCK and delta.BLOCK + new % delta.BLOCK > old
    if needs_balanced_windows or item['payload']['algorithm'] == midblock_window.ALGORITHM:
        result = medium_payload(original,target,sink,before,after,known_member,prefix,checkpoint,
                                item['payload']['algorithm'])
        if progress:
            progress(new)
        return result
    return arc20_stock_delta.write(original, target, sink, original_size=before['size'], output_size=after['size'],
        stock_sha256=before['sha256'], allowed_member=known_member,
        unchanged_prefix=prefix, checkpoint=checkpoint, progress=progress)


def medium_payload(original,target,sink,before,after,allowed_member,prefix,checkpoint,wire_algorithm):
    old, new = before['size'], after['size']
    if original.seek(0,2) != old:
        raise PatchError('source_changed')
    if target.seek(0,2) != new:
        raise PatchError('output_changed')
    ranges = arc20_stock_delta.verified_ranges(original,target,old,new,allowed_member,prefix,checkpoint)
    for source, destination, length in ranges:
        for offset in range(0,length,delta.CHUNK):
            checkpoint()
            width = min(delta.CHUNK,length-offset)
            if exact(original,source+offset,width) != exact(target,destination+offset,width):
                raise PatchError('output_changed')
    if wire_algorithm == midblock_window.ALGORITHM:
        stock, revised = exact(original,0,old), exact(target,0,new)
        result = dict(original_sha256=sha256(stock).hexdigest(),output_sha256=sha256(revised).hexdigest(),literal_bytes=0)
        payload = midblock_window.encode(stock,revised)
        if sink.write(payload) != len(payload):
            raise PatchError('invalid_outputs')
    else:
        result = balanced(original,target,sink,old,new,checkpoint)
    if result['original_sha256'] != before['sha256']:
        raise PatchError('source_changed')
    if result['output_sha256'] != after['sha256']:
        raise PatchError('output_changed')
    return result
