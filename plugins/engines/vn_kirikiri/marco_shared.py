# SPDX-License-Identifier: GPL-3.0-only
"""Explicit all-occurrence review of shared PIMG slots. Independent of ordinary editing."""
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import GameAssetError

from . import pimg_layers, tlg5


@dataclass(frozen=True)
class Group:
    source_sha256: str
    slot: int
    owner: int
    aliases: tuple[int, ...]


def _check(ok):
    if not ok:
        raise GameAssetError('layout', 'Expected the entire reviewed shared PIMG group')


def _groups(raw, layout):
    digest = sha256(raw).hexdigest()
    owner = {slot: layer for layer, slot, kind in layout.links if kind == 'direct'}
    aliases = {}
    for layer, slot, kind in layout.links:
        if kind == 'shared':
            _check(slot in owner and slot not in layout.editable)
            aliases.setdefault(slot, []).append(layer)
    return tuple(Group(digest, slot, owner[slot], tuple(aliases[slot])) for slot in sorted(aliases))


def groups(raw):
    """Report one group per shared physical slot, using zero-based native layers."""
    return _groups(raw, pimg_layers.inspect(raw))


def _known(token, known):
    _check(type(token) is Group and type(token.source_sha256) is str and type(token.slot) is int
           and type(token.owner) is int and type(token.aliases) is tuple
           and 0 < len(token.aliases) <= 8192 and all(type(i) is int for i in token.aliases)
           and token == known.get(token.slot))


def read(raw, group):
    layout = pimg_layers.inspect(raw)
    _known(group, {g.slot: g for g in _groups(raw, layout)})
    start, end = layout.spans[group.slot]
    return tlg5.decode(raw[start:end], pimg=True)


def rewrite(raw, updates):
    """Require one exact group token for each explicitly approved RGBA replacement."""
    layout = pimg_layers.inspect(raw)
    known = {g.slot: g for g in _groups(raw, layout)}
    _check(type(updates) is dict and len(updates) <= len(known))
    blocks, targets = {}, {}
    total = 0
    for group, pixels in updates.items():
        _known(group, known)
        slot = group.slot
        a, b = layout.spans[slot]
        original = tlg5.decode(raw[a:b], pimg=True)
        _check(type(pixels) is bytes and len(pixels) == len(original.pixels))
        if pixels == original.pixels:
            continue
        blocks[slot] = tlg5.encode(original, pixels, pimg=True)
        targets[slot] = pixels
        total += len(blocks[slot])
        _check(total <= pimg_layers._MAX_FILE)
    if not blocks:
        return raw
    output = pimg_layers._assemble(raw, layout, blocks)
    fresh = pimg_layers.inspect(output)
    _check(layout.links == fresh.links and layout.table == fresh.table
           and raw[44:layout.table] == output[44:fresh.table])
    for slot, ((a, b), (u, v)) in enumerate(zip(layout.spans, fresh.spans, strict=True)):
        if slot in targets:
            _check(tlg5.decode(output[u:v], pimg=True).pixels == targets[slot])
        else:
            _check(memoryview(raw)[a:b] == memoryview(output)[u:v])
    return output


def verify_edit(before, after):
    """Reconstruct only changes to shared pixel data, never names or relationships."""
    source = pimg_layers.inspect(before)
    target = pimg_layers.inspect(after)
    _check(source.links == target.links and len(source.spans) == len(target.spans)
           and source.table == target.table and before[44:source.table] == after[44:target.table])
    groups_by_slot = {group.slot: group for group in _groups(before, source)}
    updates = {}
    for i, ((a, b), (u, v)) in enumerate(zip(source.spans, target.spans, strict=True)):
        if memoryview(before)[a:b] == memoryview(after)[u:v]:
            continue
        _check(i in groups_by_slot)
        updates[groups_by_slot[i]] = tlg5.decode(after[u:v], pimg=True).pixels
    _check(bool(updates) and rewrite(before, updates) == after)
