# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-relative patch transport for the exact full English Edo STCM recipe."""

from dataclasses import replace
from fnmatch import fnmatchcase
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryFile

from plugins.vn_dwpack.archive import DwPackArchive, directory, member_data
from plugins.vn_hakuoki_fixed_controls.native_stcm import MAX_BYTES as SCRIPT_BUDGET
from plugins.vn_hakuoki_fixed_controls.quote_interiors import EdoQuoteInteriors
from scriptneko.game_patches.edo_game6_story_stock import PAC_CONFIG, PINS, STORY, STORY_CONFIG
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import FormatError, GameAssetError


IDENTITY = ('profile_hakuoki_edo_blossoms:windows-733340-en-complete-stcm-story', '2.19.0')
STOCK = PINS[STORY]
PATTERNS = ('script/en/1*', 'script/en/2*', 'script/en/3*')
MAX_OUTPUT = STOCK['size'] + 56 * SCRIPT_BUDGET * 2
CHUNK = 1024**2


def require(condition):
    if not condition:
        raise PatchError('invalid_outputs')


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
    require(source['sha256'] == STOCK['sha256'] and source['archive'] == {
        'codec_id': 'vn_dwpack:archive', 'version': '1.0.0', 'config': PAC_CONFIG})
    require(source['rules'] == [{'pattern': pattern, 'kind': 'dialogue', 'codec': {
        'codec_id': EdoQuoteInteriors.format_id, 'version': '1.0.0', 'config': STORY_CONFIG}} for pattern in PATTERNS])
    return True


def canonical_document(codec, original, target):
    old = codec.parse(original, STORY_CONFIG)
    new = codec.parse(target, STORY_CONFIG)
    stock, _ = codec._qualified_source(target, 'edo')
    require(stock == original)
    pairs = tuple(zip(old.units, new.units, strict=True))
    require(all(replace(left, source=right.source) == right for left, right in pairs)
            and any(left.source != right.source for left, right in pairs))
    return new.raw


def checked_ranges(original, target, original_size, output_size, checkpoint):
    if (original_size != STOCK['size'] or original.seek(0, 2) != original_size
            or sha256(exact(original, 0, original_size)).hexdigest() != STOCK['sha256']):
        raise PatchError('source_changed')
    require(original_size < output_size <= MAX_OUTPUT and target.seek(0, 2) == output_size)
    try:
        before, _, _ = directory(original)
        after, _, _ = directory(target)
        require(len(before) == len(after) == 188)
        admitted = {i for i, slot in enumerate(before) if any(fnmatchcase(slot.name, option) for option in PATTERNS)}
        require(len(admitted) == 56 and all(before[i].name.endswith('.dat') for i in admitted))
        codec, copies, changes = EdoQuoteInteriors(), [], {}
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
        # Compare the complete ordinary output, including every untouched archive byte.
        codec = DwPackArchive()
        with TemporaryFile() as computed:
            codec.rebuild(original, codec.inspect(original, PAC_CONFIG), changes, computed, PAC_CONFIG)
            require(computed.seek(0, 2) == output_size)
            for offset in range(0, output_size, CHUNK):
                checkpoint()
                width = min(CHUNK, output_size - offset)
                require(exact(computed, offset, width) == exact(target, offset, width))
    except (FormatError, GameAssetError, ValueError) as error:
        raise PatchError('invalid_outputs') from error
    return copies


def package_write(item, original, target, destination, checkpoint):
    require(item['name'] == item['path'] == STORY and item['original'] == STOCK)
    old, new = item['original']['size'], item['output']['size']
    copies = checked_ranges(original, target, old, new, checkpoint)
    result = encode(original, target, destination, old, new, copies, checkpoint)
    if result['literal_bytes'] or result['original_sha256'] != STOCK['sha256'] or result['output_sha256'] != item['output']['sha256']:
        raise PatchError('output_changed')
    return result
