# SPDX-License-Identifier: GPL-3.0-only
"""Conservative edits to fixed-geometry Summer Pockets records with zero flags."""
from collections.abc import Mapping
from contextlib import ExitStack
from struct import iter_unpack, unpack_from
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .archive import LucaPakCodec, _Entry, _Snapshot, _aliases, _fail, _length
from .cz import MAX_BYTES, MAX_PIXELS
from .summer_layer_art import SummerLayerArchive, VIEW


EVENT = 'summer-rb-1.4.2.1-safe-event-stills'
OTHER = 'summer-rb-1.4.2.1-safe-other-stills'
PARTS = 'summer-rb-1.4.2.1-safe-part-stills'
SYSTEM = 'summer-rb-1.4.2.1-safe-system-stills'
FAMILIES = {
    EVENT: (856, 1001, 6, ((3, 1), (4, 2), (11, 8), (1, 2)), 0, 442, {3: 15}, 0),
    OTHER: (2127, 25001, 7, ((3, 1), (11, 8), (1, 2)), 0, 0, {2: 6, 3: 365}, 0),
    PARTS: (436, 64000, 6, ((3, 1), (11, 8)), 7, 0, {3: 5}, 3),
    SYSTEM: (109, 60001, 6, ((3, 1), (11, 8)), 0, 0, {3: 18}, 0),
}
SHAPES = {
    (b'CZ0\0', 64, 8): 'cz0-summer-rb-v1',
    (b'CZ0\0', 64, 248): 'cz0-summer-rb-v1',
    (b'CZ0\0', 64, 32): 'cz0-summer-rb-v1',
    (b'CZ1\0', 28, 8): 'cz1-v1',
    (b'CZ1\0', 28, 248): 'cz1-indexed8-tag248-v1',
    (b'CZ1\0', 28, 32): 'cz1-v1',
    (b'CZ3\0', 28, 32): 'cz3-v1',
    (b'CZ3\0', 36, 32): 'cz3-v1',
    (b'CZ4\0', 28, 32): 'cz4-v1',
    (b'CZ4\0', 36, 32): 'cz4-v1',
}


class SummerMixedArtArchive(SummerLayerArchive):
    codec_id = 'vn_luca:summer-rb-safe-still-art'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or type(config['variant']) is not str or config['variant'] not in FAMILIES):
            _fail('config', 'Select the exact Summer Pockets still artwork archive family')

    def _index(self, source, config, *, geometry):
        self.validate_config(config)
        size, first, flags, kinds, name_gap, count_parents, positive_flags, opaque = FAMILIES[config['variant']]
        index = self.viewer.inspect(source, VIEW)
        facts = index.state
        if ((len(index.members), index.members[0].state.native_id, facts.flags) != (size, first, flags)
                or facts.block_size != 2048
                or bool(facts.subdir_at) != bool(name_gap)
                or facts.subdir_at and facts.names_at - facts.subdir_at != name_gap
                or tuple((item.kind, item.width) for item in facts.descriptors) != kinds):
            _fail('variant', 'Summer Pockets still art index differs from the admitted native layout')
        offsets = {item.kind: item.offset for item in facts.descriptors}
        if 4 in offsets and any(facts.metadata[offsets[4]:offsets[4] + 2 * size]):
            _fail('variant', 'Summer Pockets reserved still art auxiliary table unexpectedly changed')
        mask = facts.metadata[offsets[3]:offsets[3] + size]
        distinct = {value: mask.count(value) for value in set(mask) if value}
        if distinct != positive_flags:
            _fail('variant', 'Summer Pockets still art flags differ from verified source')
        ids = ([value for value, in iter_unpack('<H',
                 facts.metadata[offsets[1]:offsets[1] + size * 2])] if 1 in offsets else [0] * size)
        if sum(bool(value) for value in ids) != count_parents:
            _fail('variant', 'Summer Pockets still parent identities changed')

        members, rects = [], []
        # Exact released PARTS recipe carries three known opaque slots by
        # ordinal. Renamed checked members keep the recipe data asset-free.
        opaque_ids = {415, 434, 435} if config['variant'] == PARTS else set()
        for member in index.members:
            raw = member.state
            if geometry:
                header = self._read(source, raw.offset, min(raw.length, 64))
                image = self.header(header)
                if (image is None) != (raw.ordinal in opaque_ids):
                    _fail('variant', 'Unexpected opaque Summer Pockets still asset slot')
                if image and flags == 7:
                    start = facts.optional_at + raw.ordinal * 12
                    end, = unpack_from('<I', header, 4)
                    if facts.metadata[start:start + 12] != header[24:min(32, end)].ljust(12, b'\0'):
                        _fail('variant', 'Summer Pockets texture header differs from stored trim metadata')
                rects.append(image)
            entry = _Entry(raw.offset, raw.length, raw.ordinal, raw.native_id)
            route = 'native-preserved/' if mask[raw.ordinal] or raw.ordinal in opaque_ids else ''
            members.append(ArchiveMember(member.key, route + member.name, member.size, entry))

        if geometry:
            if sum(row is None for row in rects) != opaque:
                _fail('variant', 'Unexpected number of non-picture fields in Summer Pockets still archive')
            for ordinal, parent in enumerate(ids):
                if not parent:
                    continue
                i = parent - first
                if not 0 <= i < size or i == ordinal or ids[i] or not rects[i] or not rects[ordinal]:
                    _fail('variant', 'Summer Pockets still layer requires exact known parent linkage')
                _, a, b, c, d = rects[i]
                _, x, y, right, bottom = rects[ordinal]
                if not (a <= x < right <= c and b <= y < bottom <= d):
                    _fail('variant', 'Summer Pockets still layer falls outside its recorded parent bounds')
        members = tuple(members)
        state = _Snapshot(facts.size, facts.metadata, facts.signature, facts.block_size, facts.flags,
                          False, members, facts.table_at, offsets[11])
        return ArchiveIndex(self.codec_id, members, state)

    @staticmethod
    def header(raw):
        if len(raw) < 28:
            return None
        size, wide, high, depth = unpack_from('<IHHH', raw, 4)
        variant = SHAPES.get((raw[:4], size, depth))
        if not variant or len(raw) < size or not 0 < wide * high <= MAX_PIXELS:
            return None
        x, y = unpack_from('<hh', raw, 24)
        return variant, x, y, x + wide, y + high

    def rebuild(self, source, index, replacements, output, config):
        canonical = self._checked(source, index, config)
        if not isinstance(replacements, Mapping):
            _fail('stream', 'Summer Pockets still archive requires mapped replacement streams')
        flag_at, = unpack_from('<I', canonical.state.metadata, 36)
        valid, total = {}, 0
        with ExitStack() as scope:
            for key, replacement in replacements.items():
                row = canonical.member(key)
                if canonical.state.metadata[flag_at + row.state.ordinal]:
                    _fail('variant', 'Summer Pockets native flag semantics are unqualified for editing')
                old = self._read(source, row.state.offset, min(row.size, 64))
                shape = self.header(old)
                if shape is None:
                    _fail('variant', 'Summer Pockets opaque members must remain unchanged')
                length = _length(replacement)
                total += length
                if not 28 <= length <= MAX_BYTES or total > 4*1024**3:
                    _fail('limit', 'Summer Pockets still image edit exceeds its byte budget')
                if _aliases(replacement, source) or _aliases(replacement, output):
                    _fail('stream', 'Summer Pockets still image edits need independent streams')
                raw = self._read(replacement, 0, length)
                size, = unpack_from('<I', old, 4)
                if raw[:size] != old[:size]:
                    _fail('variant', 'Summer Pockets still image header and geometry must be preserved')
                self.images._parse(raw, shape[0])
                spool = scope.enter_context(TemporaryFile())
                spool.write(raw)
                valid[key] = spool
            LucaPakCodec.rebuild(self, source, index, valid, output, config)
