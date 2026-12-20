# SPDX-License-Identifier: GPL-3.0-only
"""Validate the typed Ch.4 appended BC stream geometry and bilingual fields."""

from struct import pack_into, unpack_from
from dataclasses import replace

from plugins.vn_higurashi4_scene_labels import combined as c
from . import higurashi4_scene_stock_delta as single

ORIGINAL = {'HigurashiEp04_Data/sharedassets0.assets': (13145896, '3f0c8675bcc6bce45695bded1a0d37369cc410399b561c285376ff57b0c2a744'), 'HigurashiEp04_Data/sharedassets0.assets.resS': (86012744, 'aba8339e7b8043a2fbe8dec65ecc1fdc2e2a486259877d18c57c0a839a5cce91')}
SLOTS = {'bc1/object-000021': (22, 6291456, 240000, 72), 'bc3/object-000028': (29, 54529832, 1728, 80), 'bc3/object-000038': (39, 63910768, 1398128, 76), 'bc3/object-000039': (40, 65308896, 1728, 80)}


def ensure(value, detail):
    if not value:
        raise ValueError(detail)


def same_runs(before, after, minimum=64):
    ensure(len(before) == len(after), 'BC stock layout guard at source line 38')
    start = 0
    for i, (a, b) in enumerate(zip(before, after, strict=True)):
        if a != b:
            if i - start >= minimum:
                yield (start, i - start)
            start = i + 1
    if len(before) - start >= minimum:
        yield (start, len(before) - start)

def donor_plans(original, edited, prior_index, new_index, slots, check=lambda: None):
    restored = ORIGINAL[c.SIDECAR][0]
    available = []
    for key, (path_id, anchor, count, header) in slots.items():
        before, new = (index.member(key).state for index in (prior_index, new_index))
        ensure(before.pixel_file == new.pixel_file == c.SIDECAR, 'BC stock layout guard at source line 54')
        ensure(before.layout == replace(new.layout, stream_offset=before.layout.stream_offset), 'BC stock layout guard at source line 55')
        ensure(before.pixel_offset == anchor and before.layout.byte_count == count and (before.layout.pixel_offset == header), 'BC stock layout guard at source line 56')
        ensure(prior_index.state.asset_index.member(before.object_key).state.path_id == path_id, 'BC stock layout guard at source line 57')
        available.append((new.pixel_offset, anchor, count, path_id))
    copies = [(0, 0, restored)]
    ensure(single.exact(original, 0, 1) == single.exact(edited, 0, 1), 'BC stock layout guard at source line 60')
    single.same_prefix(original, edited, 0, restored, check)
    offsets = {}
    bytes_used = restored
    for position, anchor, count, path_id in sorted(available):
        check()
        padding = -bytes_used % 4
        ensure(position == bytes_used + padding, 'BC stock layout guard at source line 67')
        ensure(single.exact(edited, bytes_used, padding) == bytes(padding), 'BC stock layout guard at source line 68')
        source = single.exact(original, anchor, count)
        target = single.exact(edited, position, count)
        ensure(source != target, 'BC stock layout guard at source line 71')
        copies.extend(((anchor + start, position + start, length) for start, length in same_runs(source, target)))
        bytes_used = position + count
        offsets[path_id] = position
    ensure(edited.seek(0, 2) == bytes_used, 'BC stock layout guard at source line 75')
    return (copies, offsets)

def asset_plan(codec, old, new, original, edited, offsets, slots, *, require_all=True, check=lambda: None):
    a, b = (index.state.asset_index for index in (old, new))
    ensure(a.state.data_offset == b.state.data_offset == c.EDITION.data_offset, 'BC stock layout guard at source line 81')
    data = bytearray(a.state.prefix)
    pack_into('>I', data, 4, b.state.size)
    unchanged = 0
    expected = {**{row[0]: row[1:] for row in slots.values()}, **{path: None for path in c.LABELS}}
    changed = set()
    single.same_prefix(original, edited, a.state.data_offset, a.state.size - a.state.data_offset, check)
    stop = a.state.size
    for prior, next_ in zip(a.members, b.members, strict=True):
        check()
        ra, rb = (prior.state, next_.state)
        ensure(prior.key == next_.key and prior.name == next_.name, 'BC stock layout guard at source line 92')
        ensure((ra.path_id, ra.ordinal, ra.class_id, ra.type_id, ra.offset_field, ra.size_field) == (rb.path_id, rb.ordinal, rb.class_id, rb.type_id, rb.offset_field, rb.size_field), 'BC stock layout guard at source line 93')
        if ra == rb:
            unchanged += 1
            continue
        ensure(ra.path_id in expected, 'BC stock layout guard at source line 98')
        pos = a.state.data_offset + rb.relative_offset
        pad = -(stop - a.state.data_offset) % 8
        ensure(pos == stop + pad and single.exact(edited, stop, pad) == bytes(pad), 'BC stock layout guard at source line 101')
        old_native = single.object_raw(codec.serialized, original, a, ra)
        new_native = single.object_raw(codec.serialized, edited, b, rb)
        if ra.path_id in offsets:
            anchor, count, header = expected[ra.path_id]
            ensure(unpack_from('<II', old_native, header) == (anchor, count), 'BC stock layout guard at source line 106')
            authorized = bytearray(old_native)
            pack_into('<I', authorized, header, offsets[ra.path_id])
            ensure(new_native == authorized, 'BC stock layout guard at source line 109')
        else:
            en, ja = c.fields(old_native, c.EDITION)
            new_en, new_ja = c.fields(new_native, c.EDITION)
            ensure(old_native[:32] == new_native[:32] and new_en != en and (new_ja == ja), 'BC stock layout guard at source line 113')
        pack_into('<I', data, ra.offset_field, rb.relative_offset)
        pack_into('<I', data, ra.size_field, rb.size)
        stop = pos + rb.size
        changed.add(ra.path_id)
    ensure(stop == b.state.size and data == b.state.prefix, 'BC stock layout guard at source line 118')
    ensure(changed == set(expected) if require_all else set(offsets) <= changed <= set(expected), 'BC stock layout guard at source line 119')
    return ([(a.state.data_offset, a.state.data_offset, a.state.size - a.state.data_offset)], unchanged)
