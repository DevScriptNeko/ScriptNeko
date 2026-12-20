# SPDX-License-Identifier: GPL-3.0-only
"""Private stock-relative patch transport for the six-carrier Kyoto draft."""

from dataclasses import replace
from fnmatch import fnmatchcase
from hashlib import sha256
from io import BytesIO
import json
from tempfile import TemporaryFile

from plugins.vn_dwpack import archive as dw
from plugins.vn_hakuoki_fixed_controls.native_stcm import MAX_BYTES as SCRIPT_BUDGET
from plugins.vn_hakuoki_fixed_controls.punctuation_dialogue import EnglishStoryPunctuation
from scriptneko.game_patches import edo_game_final_stock as gallery
from scriptneko.game_patches import kyoto_game2_stock as game2
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode, exact
from scriptneko.sdk import FormatError, GameAssetError

from . import kyoto_partition_stock as partitions


IDENTITY = ('profile_hakuoki_kyoto_winds:windows-589530-en-complete-admitted-story-and-five-game-banks', '2.13.0')
SOURCE_PIN = '5a6d3a048a701653d7713dc631b9e95893b3eac745f0c085df1486e25aa8f337'
PINS = partitions.PINS | {game2.GAME2: game2.PINS[game2.GAME2]}
STORY = game2.STORY
CONFIG = {'edition': 'kyoto'}
PAC = {'variant': dw.VARIANT}
MAX_STORY_OUTPUT = PINS[STORY]['size'] + 95 * SCRIPT_BUDGET * 2
BLOCK = 1024**2
require = game2.require


def selected(profile, plan, outputs, extras):
    if (profile.get('profile_id'), profile.get('version')) == ('profile_hakuoki_kyoto_winds:windows-589530-en-complete-inline-branches', '2.16.0'):
        wire = json.dumps(profile['sources'], ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
        require(not extras and sha256(wire).hexdigest() == '60c22701b471464ac897100f5e9a1e3a30c2d8808d96cf43ea19bc472a8ba192')
        source, *rest = profile['sources']
        rules = [dict(r, codec=dict(r['codec'], codec_id='vn_hakuoki_fixed_controls:kyoto-punctuation-roles')) for r in source['rules']]
        base = dict(profile, profile_id='profile_hakuoki_kyoto_winds:windows-589530-en-combined-punctuation-actors', version='2.15.0', sources=[dict(source, rules=rules), *rest])
        return (*selected(base, plan, outputs, extras), True)
    if (profile.get('profile_id'), profile.get('version')) == ('profile_hakuoki_kyoto_winds:windows-589530-en-combined-punctuation-actors', '2.15.0'):
        # Keep the original six-source admission and writer. Only STORY labels differ.
        wire = json.dumps(profile['sources'], ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
        require(not extras and sha256(wire).hexdigest() == '5bb8cff9d2bbbbd0b6786963be3ec7bbc3299886613348a438477221d03f01e0')
        source, *rest = profile['sources']
        rules = [dict(r, codec=dict(r['codec'], codec_id=EnglishStoryPunctuation.format_id)) for r in source['rules']]
        profile = dict(profile, profile_id=IDENTITY[0], version=IDENTITY[1], sources=[dict(source, rules=rules), *rest])
        if len(plan['files']) == len(outputs) == 1:
            row = plan['files'][0]
            require(row['name'] == outputs[0]['name'] == row['path'] == STORY)
            if any(row[key] != value for key, value in PINS[STORY].items()):
                raise PatchError('source_changed')
            return tuple(r['pattern'] for r in rules), {}
    if (profile.get('profile_id'), profile.get('version')) != IDENTITY:
        return None
    keys, definitions, files = PINS.keys(), profile['sources'], plan['files']
    require(not extras and len(definitions) == len(files) == len(outputs) == len(keys))
    require(keys == {row['name'] for row in definitions} == {row['name'] for row in files} == {row['name'] for row in outputs})
    wire = json.dumps(definitions, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    require(sha256(wire).hexdigest() == SOURCE_PIN)
    for row in files:
        name = row['name']
        if row['path'] != name or any(row[key] != value for key, value in PINS[name].items()):
            raise PatchError('source_changed')
    sources = {row['name']: row for row in definitions}
    assert definitions[0]['name'] == STORY
    story = tuple(row['pattern'] for row in sources[STORY]['rules'])
    require(len(story) == 43)
    game2_table = game2.load_catalogue()
    require(game2_table['stock'] == PINS[game2.GAME2]['sha256'])
    selected_banks = {game2.GAME2: [(name, size, flag, digest, leaves)
                                  for name, size, flag, digest, (leaves, _) in game2_table['parents']]}
    expected_story = game2.expected_sources()[0]
    for (profile_id, version), parts in partitions.IDENTITIES.items():
        allowed = {STORY, *(partitions.GAME[part] for part in parts)}
        rows = [row for row in files if row['name'] in allowed]
        subset = [row for row in outputs if row['name'] in allowed]
        part_recipe = {'profile_id': profile_id, 'version': version,
                       'sources': [expected_story, *(sources[name] for name in sorted(allowed - {STORY}))]}
        selected_banks |= partitions.selected(part_recipe, {'files': rows}, subset, [])
    assert selected_banks.keys() == keys - {STORY}
    return story, selected_banks


def story_copies(original, target, original_size, output_size, patterns, checkpoint, *, branches=False):
    stock = PINS[STORY]
    if original_size != stock['size'] or original.seek(0, 2) != original_size or sha256(exact(original, 0, original_size)).hexdigest() != stock['sha256']:
        raise PatchError('source_changed')
    require(original_size < output_size <= MAX_STORY_OUTPUT and target.seek(0, 2) == output_size)
    old, base, _ = dw.directory(original)
    new, other_base, _ = dw.directory(target)
    require(len(old) == len(new) == 239 and base == other_base)
    admitted = {i for i, row in enumerate(old) if any(fnmatchcase(row.name, pattern) for pattern in patterns)}
    require(len(admitted) == 95 and all(old[i].name.endswith('.dat') for i in admitted))
    if branches:
        from plugins.vn_hakuoki_fixed_controls.kyoto_branches import KyotoInlineBranchText
        codec = KyotoInlineBranchText()
    else:
        codec = EnglishStoryPunctuation()
    copies, edits, cursor, end = [], {}, 0, original_size
    for ordinal, (before, after) in enumerate(zip(old, new, strict=True)):
        checkpoint()
        if before == after:
            continue
        require(ordinal in admitted and before.name == after.name and before.record == after.record
                and before.compressed == after.compressed == 1 and after.offset == end)
        end += after.stored
        original_body, revised = dw.member_data(original, before), dw.member_data(target, after)
        initial = codec.parse(original_body, CONFIG)
        final = codec.parse(revised, CONFIG)
        pairs = tuple(zip(initial.units, final.units, strict=True))
        require((codec.stock(revised)[0] if branches else codec._qualified_source(revised, 'kyoto')[0]) == original_body)
        require(all(replace(left, source=right.source) == right for left, right in pairs))
        changes = {left.key: right.source for left, right in pairs if left.source != right.source}
        require(bool(changes) and codec.render(initial, changes, CONFIG) == revised)
        copies.append((cursor, cursor, before.record-cursor))
        cursor = before.record+16
        edits[f'member-{ordinal:05d}'] = BytesIO(revised)
    require(bool(edits) and end == output_size)
    copies.append((cursor, cursor, original_size-cursor))
    archive = dw.DwPackArchive()
    with TemporaryFile() as computed:
        archive.rebuild(original, archive.inspect(original, PAC), edits, computed, PAC)
        require(computed.seek(0, 2) == output_size)
        for offset in range(0, output_size, BLOCK):
            checkpoint()
            count = min(BLOCK, output_size-offset)
            require(exact(computed, offset, count) == exact(target, offset, count))
    return copies


def write(item, original, target, destination, selection, checkpoint):
    name = item['name']
    require(name in PINS and item['original'] == PINS[name] and item['path'] == name)
    patterns, banks, *branches = selection
    old, new = item['original']['size'], item['output']['size']
    try:
        if name == STORY:
            spans = story_copies(original, target, old, new, patterns, checkpoint, branches=bool(branches))
        else:
            spans = gallery.copies(original, target, old, new, banks[name], allow_png=False, checkpoint=checkpoint)
    except (FormatError, GameAssetError, ValueError) as error:
        raise PatchError('invalid_outputs') from error
    result = encode(original, target, destination, old, new, spans, checkpoint)
    if (result['literal_bytes'] or result['original_sha256'] != PINS[name]['sha256']
            or result['output_sha256'] != item['output']['sha256']):
        raise PatchError('output_changed')
    return result
