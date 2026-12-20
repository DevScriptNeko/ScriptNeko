# SPDX-License-Identifier: GPL-3.0-only
"""Encode only canonical exact-width changes to NG's admitted event fields."""

from io import BytesIO

from plugins.vn_spirit_hunter_ng_bra import qualified_event_text as event
from scriptneko.game_patches.delta_shifted_xor import encode
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.reader import require
from scriptneko.sdk import FormatError, GameAssetError


FAMILY = 'profile_spirit_hunter_ng_clear_event_qa:windows-1100430-'
PROFILES = {(FAMILY+'en-clear-system-text','1.0.0'):'System.bra',
            (FAMILY+'ja-clear-system-text','1.0.0'):'SystemJP.bra'}
STOCK = {'System.bra': {'size':10674582, 'sha256':'3856bbbc08c37c4adf5208b1d417b334ad5c4c1301fdfe78a7d84e373fa4f08f'},
         'SystemJP.bra': {'size':12214263, 'sha256':'dd9aea461cfa2d63ee4a74fbb1ed785880688def2eb4f46f2692a4fad44574ca'}}


def selected(profile, plan, extras):
    carrier = PROFILES.get((profile.get('profile_id'), profile.get('version')))
    if carrier is None:
        return False
    require(not extras and len(plan['files']) == 1, 'invalid_outputs')
    row, = plan['files']
    require(row['name'] == row['path'] == carrier, 'invalid_outputs')
    require({key:row[key] for key in ('sha256', 'size')} == STOCK[carrier], 'source_changed')
    return True


def stock_spans(original, target, expected, checkpoint):
    codec = event.ClearEventArchive()
    try:
        before, after = (codec.inspect(stream, event.CONFIG) for stream in (original,target))
        old, revised = (index.state[0] for index in (before,after))
        require(old.digest.hex() == expected['original']['sha256'], 'source_changed')
        require(revised.digest.hex() == expected['output']['sha256'] and
                event.bra.length(target) == expected['output']['size'], 'output_changed')
        require([(row.key,row.name) for row in old.entries] == [(row.key,row.name) for row in revised.entries], 'output_changed')
        source_members = {row.key:row for row in before.state[1]}
        output_members = {row.key:row for row in after.state[1]}
        replacements = {}
        for key,row in source_members.items():
            checkpoint()
            original_bytes = event.bra.body(original, row)
            changed_bytes = event.bra.body(target, output_members[key])
            if changed_bytes != original_bytes:
                replacements[key] = BytesIO(changed_bytes)
        require(bool(replacements), 'invalid_outputs')
        with BytesIO() as canonical:
            codec.rebuild(original, before, replacements, canonical, event.CONFIG)
            require(event.bra.index(canonical, system=True) == revised, 'output_changed')
    except (FormatError, GameAssetError) as error:
        raise PatchError('output_changed') from error
    spans = []
    for left,right in sorted(zip(old.entries,revised.entries,strict=True),key=lambda pair: pair[0].offset):
        if left.key in replacements:
            continue
        require(left.packed == right.packed, 'output_changed')
        count = event.bra.MEMBER.size+left.packed
        if spans and spans[-1][0]+spans[-1][2] == left.offset and spans[-1][1]+spans[-1][2] == right.offset:
            start,target_at,length = spans.pop()
            spans.append((start,target_at,length+count))
        else:
            spans.append((left.offset,right.offset,count))
    return tuple(spans)


def write(item, original, target, output, checkpoint):
    name = item['name']
    require(name in STOCK and name == item['path'] and item['original'] == STOCK[name], 'invalid_outputs')
    spans = stock_spans(original,target,item,checkpoint)
    result = encode(original,target,output,item['original']['size'],item['output']['size'],spans,checkpoint)
    require(result['literal_bytes'] == 0 and result['original_sha256'] == item['original']['sha256'] and
            result['output_sha256'] == item['output']['sha256'], 'output_changed')
    return result
