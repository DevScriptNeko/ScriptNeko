# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative delivery for canonical mixed Edo STCM and inline branch edits."""

from dataclasses import replace
from fnmatch import fnmatchcase
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryFile

from plugins.vn_dwpack.archive import DwPackArchive, directory, member_data
from scriptneko.game_patches import edo_full_story_stock as base
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import FormatError, GameAssetError

IDENTITY = ('profile_hakuoki_edo_blossoms:windows-733340-en-complete-stcm-and-inline-branches', '2.21.0')
FORMAT = 'vn_hakuoki_edo_inline_branches:exact-english-story'
CONFIG = {'edition': 'edo', 'scope': 'explicit-inline-branches-v1'}
STORY, STOCK, PAC_CONFIG = base.STORY, base.STOCK, base.PAC_CONFIG
PATTERNS = base.PATTERNS
require = base.require


def adapter():
    from plugins.vn_hakuoki_edo_inline_branches.bindings import BINDINGS
    from plugins.vn_hakuoki_edo_inline_branches.text import EdoInlineBranchText

    return EdoInlineBranchText(BINDINGS)


def selected(profile, plan, outputs, extras):
    if (profile.get('profile_id'), profile.get('version')) != IDENTITY:
        return False
    require(not extras and len(plan['files']) == len(outputs) == len(profile['sources']) == 1)
    original, = plan['files']
    output, = outputs
    source, = profile['sources']
    require(original['path'] == original['name'] == output['name'] == source['name'] == STORY)
    if any(original[key] != value for key, value in STOCK.items()):
        raise PatchError('source_changed')
    expected_archive = {'codec_id': 'vn_dwpack:archive', 'version': '1.0.0', 'config': PAC_CONFIG}
    expected_format = {'codec_id': FORMAT, 'version': '1.0.0', 'config': CONFIG}
    require(source['sha256'] == STOCK['sha256'] and source['archive'] == expected_archive)
    require(source['rules'] == [{'pattern': pattern, 'kind': 'dialogue', 'codec': expected_format} for pattern in PATTERNS])
    return True


def canonical_document(codec, original, target):
    source = codec.parse(original, CONFIG)
    final = codec.parse(target, CONFIG)
    require(codec.stock(target)[0] == original)
    pairs = tuple(zip(source.units, final.units, strict=True))
    require(all(replace(left, source=right.source) == right for left, right in pairs))
    changed = {left.key: right.source for left, right in pairs if left.source != right.source}
    require(bool(changed))
    # The typed writer separately checks the old Edo role/prose/quote rules
    # and the exact native inline branch pointers, tokens and layout.
    require(codec.render(source, changed, CONFIG) == target)
    return final.raw


def checked_ranges(original, target, original_size, output_size, checkpoint, *, reactions=False, roles=False):
    if (original_size != STOCK['size'] or original.seek(0, 2) != original_size
            or sha256(exact(original, 0, original_size)).hexdigest() != STOCK['sha256']):
        raise PatchError('source_changed')
    require(original_size < output_size <= base.MAX_OUTPUT and target.seek(0, 2) == output_size)
    try:
        before, _, _ = directory(original)
        after, _, _ = directory(target)
        require(len(before) == len(after) == 188)
        admitted = {i for i, slot in enumerate(before) if any(fnmatchcase(slot.name, option) for option in PATTERNS)}
        require(len(admitted) == 56 and all(before[i].name.endswith('.dat') for i in admitted))
        codec, copies, changes = adapter(), [], {}
        if roles:
            from plugins.vn_hakuoki_edo_inline_branches.branch_roles import EdoBranchRoles
            codec = EdoBranchRoles()
        elif reactions:
            from plugins.vn_hakuoki_edo_inline_branches.reactions import EdoReactions
            from plugins.vn_hakuoki_edo_inline_branches.bindings import BINDINGS
            codec = EdoReactions(BINDINGS)
        end, cursor = original_size, 0
        for i, (old, new) in enumerate(zip(before, after, strict=True)):
            checkpoint()
            if old == new:
                continue
            require(i in admitted and old.name == new.name and old.record == new.record
                    and old.compressed == new.compressed == 1 and new.offset == end)
            end += new.stored
            copies.append((cursor, cursor, old.record - cursor))
            cursor = old.record + 16
            revised = canonical_document(codec, member_data(original, old), member_data(target, new))
            changes[f'member-{i:05d}'] = BytesIO(revised)
        require(bool(changes) and end == output_size)
        copies.append((cursor, cursor, original_size - cursor))
        archive = DwPackArchive()
        with TemporaryFile() as computed:
            archive.rebuild(original, archive.inspect(original, PAC_CONFIG), changes, computed, PAC_CONFIG)
            require(computed.seek(0, 2) == output_size)
            for offset in range(0, output_size, base.CHUNK):
                checkpoint()
                count = min(base.CHUNK, output_size - offset)
                require(exact(computed, offset, count) == exact(target, offset, count))
    except (FormatError, GameAssetError, ValueError) as error:
        raise PatchError('invalid_outputs') from error
    return copies


def package_write(item, original, target, destination, checkpoint, *, reactions=False, roles=False):
    require(item['name'] == item['path'] == STORY and item['original'] == STOCK)
    old, new = item['original']['size'], item['output']['size']
    copies = checked_ranges(original, target, old, new, checkpoint, reactions=reactions, roles=roles)
    result = encode(original, target, destination, old, new, copies, checkpoint)
    if (result['literal_bytes'] or result['original_sha256'] != STOCK['sha256']
            or result['output_sha256'] != item['output']['sha256']):
        raise PatchError('output_changed')
    return result
