# SPDX-License-Identifier: GPL-3.0-only
"""Validate mixed CRM output and encode it relative to the installed carrier."""

from hashlib import sha256
import json
from pathlib import Path

from plugins.vn_circus_crx.dal_segno_crm_image import decode_native, setup_image
from plugins.vn_circus_crx.ending_pck import read
from scriptneko.game_patches import delta_shifted_xor
from scriptneko.game_patches.dal_segno_crm_delta import fingerprint, matches_size
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.norco_full_stock_delta import balanced
from scriptneko.sdk import GameAssetError

from plugins.vn_dal_segno_base_crm.mixed_crm_archive import MixedCrmArchive


PROFILE = ('vn_dal_segno_base_crm:en-native-unified-static', '1.8.0')
_RAW = Path(__file__).with_name('dal_segno_mixed_crm_scope.json').read_bytes()
if sha256(_RAW).hexdigest() != '0702d89cb6dc4289a3ac05243affcb140c2e11be71513f4d01caabe32d16649a':
    raise ValueError('Dal Segno unified CRM stock scope changed')
STOCK = json.loads(_RAW)


def applies(profile, item, *, scope=None):
    if (profile.get('profile_id'), profile.get('version')) != PROFILE:
        return False
    name, path = item['name'], item['path']
    if not (name.lower().endswith('.crm') or path.lower().endswith('.crm')):
        return False
    if name != path or name not in (STOCK if scope is None else scope):
        raise PatchError('invalid_outputs')
    return True


def write_item(profile, item, original, target, sink, check, *, scope=None):
    if not applies(profile, item, scope=scope):
        raise PatchError('invalid_outputs')
    name = item['name']
    stock, seal = (STOCK if scope is None else scope)[name]
    rows = [row for row in profile['sources'] if row['name'] == name]
    if len(rows) != 1 or rows[0]['sha256'] != stock or item['original']['sha256'] != stock:
        raise PatchError('source_changed')
    archive = rows[0]['archive']
    if (archive['codec_id'], archive['version'], fingerprint(archive['config'])) != (
            MixedCrmArchive.codec_id, MixedCrmArchive.version, seal):
        raise PatchError('invalid_outputs')
    return write(original, target, sink, archive['config'], stock, item['output']['sha256'], check)


def stock_spans(codec, original, revised, config):
    before = codec.inspect(original, config)
    after = codec.inspect(revised, config)
    if before.state.physical != after.state.physical or before.members == ():
        raise PatchError('invalid_outputs')
    spans = []

    def copy(old, new, length):
        if not length:
            return
        if spans and (old, new) == (spans[-1][0]+spans[-1][2], spans[-1][1]+spans[-1][2]):
            first, target, previous = spans.pop()
            spans.append((first, target, previous+length))
        else:
            spans.append((old, new, length))

    copy(0, 0, 16)
    for member in before.members:
        n = int(member.key.rsplit('-', 1)[1])
        start = 16 + 32*n
        old, new = before.state.directory, after.state.directory
        skip = 0 if old[start:start+4] == new[start:start+4] else 4
        copy(start+skip, start+skip, 32-skip)

    changed = 0
    for n in before.state.physical:
        codec.check()
        source, target = before.state.slots[n], after.state.slots[n]
        member = before.members[n]
        if (source.name, source.base) != (target.name, target.base):
            raise PatchError('invalid_outputs')
        old = read(original, source.offset, source.extent)
        new = read(revised, target.offset, target.extent)
        if old == new:
            copy(source.offset, target.offset, len(old))
            continue
        if source.marker == target.marker and source.delta == target.delta:
            if source.base is None:
                if not member.state or old[:40] != new[:40]:
                    raise PatchError('invalid_outputs')
                state, _ = setup_image(new, 0)
                decode_native(state, 0, codec.check)
                copy(source.offset, target.offset, 40)
                changed += 1
                continue
            width = 40 if source.delta is not None else len(old)
            if old[:8] != new[:8] or old[12:width] != new[12:width] and not member.state:
                raise PatchError('invalid_outputs')
            copy(source.offset, target.offset, 8)
            if len(old) == len(new) and old[12:width] == new[12:width]:
                copy(source.offset+12, target.offset+12, width-12)
                continue
            if not member.state or source.marker != b'CRXD' or old[12:72] != new[12:72]:
                raise PatchError('invalid_outputs')
            state, _ = setup_image(new[32:], 2)
            decode_native(state, 2, codec.check)
            copy(source.offset+12, target.offset+12, 60)
            changed += 1
            continue
        if (not member.state or source.marker != b'CRXJ' or target.marker != b'CRXD'
                or source.delta is None or target.delta is not None or old[:8]!=new[:8] or old[12:32]!=new[12:32]):
            raise PatchError('invalid_outputs')
        state, _ = setup_image(new[32:], 2)
        decode_native(state, 2, codec.check)
        copy(source.offset, target.offset, 8)
        copy(source.offset+12, target.offset+12, 20)
        owner = before.state.slots[source.delta]
        stock_delta = read(original, owner.offset+32, owner.extent-32)
        if stock_delta == new[32:]:
            copy(owner.offset+32, target.offset+32, len(stock_delta))
        else:
            if stock_delta[:40] != new[32:72]:
                raise PatchError('invalid_outputs')
            copy(owner.offset+32, target.offset+32, 40)
        changed += 1
    if not changed:
        raise PatchError('invalid_outputs')
    return tuple(spans)


def write(original, revised, wire, config, stock_hash, target_hash, check=lambda: None):
    old, new = original.seek(0, 2), revised.seek(0, 2)
    try:
        spans = stock_spans(MixedCrmArchive(check), original, revised, config)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    if matches_size(old, new):
        proof = delta_shifted_xor.encode(original, revised, wire, old, new, spans, check)
    else:
        proof = balanced(original, revised, wire, old, new, check)
    if (proof['original_sha256'],proof['output_sha256'],proof['literal_bytes']) != (stock_hash,target_hash,0):
        raise PatchError('output_changed')
    return proof
