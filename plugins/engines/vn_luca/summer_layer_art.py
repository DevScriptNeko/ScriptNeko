# SPDX-License-Identifier: GPL-3.0-only
"""Qualified Summer Pockets difference layers with original crop geometry."""
from collections.abc import Mapping
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import _Entry, _Snapshot, _fail, _length, _same
from .summer_gallery import SummerPocketImageArchive, VIEW


CHARACTER = 'summer-rb-1.4.2.1-character-layers'
MANUAL = 'summer-rb-1.4.2.1-manual-layers'
DECK = 'summer-rb-1.4.2.1-manual-deck-layers'
FAMILIES = {
    CHARACTER: (6045, 10001, 7, 5252, b'CZ4\0', 36, {32}, 'cz4-v1'),
    MANUAL: (172, 64500, 6, 48, b'CZ1\0', 28, {8, 32}, 'cz1-v1'),
    DECK: (157, 62000, 6, 39, b'CZ1\0', 28, {8, 32}, 'cz1-v1'),
}


class SummerLayerArchive(SummerPocketImageArchive):
    codec_id = 'vn_luca:summer-rb-fixed-layer-art'

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or type(config['variant']) is not str or config['variant'] not in FAMILIES):
            _fail('config', 'Select the exact Summer Pockets fixed-geometry linked art carrier')

    def inspect(self, source, config):
        return self._index(source, config, geometry=True)

    def _checked(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.members is not index.state.members):
            _fail('index', 'Summer Pockets linked art requires its original inspected index')
        if _length(source) != index.state.size:
            _fail('conflict', 'Summer Pockets linked art source length changed after inspection')
        # Each accessed payload has its raw XXH64 checked by the shared writer
        # and reader. A fresh read of every atlas header per member would turn
        # importing a 6,045-image archive into 36 million native disk seeks.
        canonical = self._index(source, config, geometry=False)
        if canonical.state.signature != index.state.signature:
            _fail('conflict', 'Summer Pockets linked art metadata changed after inspection')
        if not _same(index, canonical):
            _fail('index', 'Summer Pockets linked art bounds differ from canonical metadata')
        return canonical

    def _index(self, source, config, *, geometry):
        self.validate_config(config)
        count, first, flags, links, magic, expected_header, depths, _ = FAMILIES[config['variant']]
        native = self.viewer.inspect(source, VIEW)
        state = native.state
        if ((len(native.members), native.members[0].state.native_id, state.flags) != (count, first, flags)
                or state.block_size != 2048 or state.subdir_at
                or tuple((d.kind, d.width) for d in state.descriptors) != ((11, 8), (1, 2))):
            _fail('variant', 'Summer Pockets linked art descriptors differ from the qualified edition')
        hashes, parents = (item.offset for item in state.descriptors)
        entries, rectangles, parent_ids = [], [], []
        for member in native.members:
            record = member.state
            if geometry:
                if record.length < 36:
                    _fail('bounds', 'Summer Pockets linked art requires a complete CZ header')
                prefix = self._read(source, record.offset, 36)
                header, width, height, depth = unpack_from('<IHHH', prefix, 4)
                if prefix[:4] != magic or header != expected_header or depth not in depths or not width or not height:
                    _fail('variant', 'Unqualified linked CZ native canvas')
                if flags == 7:
                    at = state.optional_at + record.ordinal * 12
                    if state.metadata[at:at + 8] != prefix[24:32]:
                        _fail('variant', 'Summer Pockets linked art requires original crop metadata')
                x, y = unpack_from('<hh', prefix, 24)
                rectangles.append((x, y, x + width, y + height))
                parent_ids.append(unpack_from('<H', state.metadata, parents + record.ordinal * 2)[0])
            entry = _Entry(record.offset, record.length, record.ordinal, record.native_id)
            entries.append(ArchiveMember(member.key, member.name, member.size, entry))
        if geometry and sum(bool(value) for value in parent_ids) != links:
            _fail('variant', 'Summer Pockets linked art parent count differs from the admitted source')
        for ordinal, parent in enumerate(parent_ids):
            if not parent:
                continue
            coordinate = parent - first
            if not 0 <= coordinate < count or coordinate == ordinal or parent_ids[coordinate]:
                _fail('variant', 'Summer Pockets linked art parent must resolve without secondary links')
            left, top, right, bottom = rectangles[coordinate]
            x, y, width_end, height_end = rectangles[ordinal]
            if not (left <= x < width_end <= right and top <= y < height_end <= bottom):
                _fail('variant', 'Summer Pockets linked art lies outside the native parent coordinates')
        members = tuple(entries)
        view = _Snapshot(state.size, state.metadata, state.signature, state.block_size,
                         state.flags, False, members, state.table_at, hashes)
        return ArchiveIndex(self.codec_id, members, view)

    def image_format(self, config):
        return FAMILIES[config['variant']][-1]
