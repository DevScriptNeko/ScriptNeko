# SPDX-License-Identifier: GPL-3.0-only
"""Indexed exact Kyoto GAME0/1/3/4 raster views with fixed sidecars."""

from functools import lru_cache
from hashlib import sha256
import json

from plugins.vn_dwpack.archive import HEADER, directory, exact, size
from plugins.vn_hakuoki_gallery.cl3_facts import walk_offsets
from plugins.vn_hakuoki_gallery.compact_dwpack import MAX_NATIVE_OUTPUT, captured_member, read_exact
from plugins.vn_hakuoki_gallery.flat_gallery_archive import check, check_CL3_metadata_spans, digest, portable
from plugins.vn_hakuoki_gallery.native_gallery_profile_archive import CompositeGalleryArchive, require
from scriptneko.sdk import ArchiveIndex, ArchiveMember


ID = 'vn_hakuoki_kyoto_gallery_partitions:partition-pac'
VARIANT = 'hakuoki-kyoto-en-exact-game-index-v1'
MAX_TABLE_BYTES = 2 * 1024**2
COUNTS = {0: (566, 566), 1: (702, 4384), 3: (691, 2715), 4: (24, 25)}


def packed_hash(source, slot):
    source.seek(slot.offset)
    result = sha256()
    for offset in range(0, slot.stored, 1024**2):
        result.update(exact(source, min(1024**2, slot.stored-offset)))
    return result.hexdigest()


def stock_records(name, body):
    if name.casefold().endswith('.tid'):
        require(body.startswith(b'TID') and len(body) >= 128, 'Kyoto direct raster header changed')
        return [[[None, name, 0, len(body), sha256(body[:128]).hexdigest()]], None]
    require(name.casefold().endswith('.cl3'), 'Unknown Kyoto gallery record')
    check_CL3_metadata_spans(body)
    records = [[index, name, offset, extent, sha256(body[offset:offset+128]).hexdigest()]
               for index, (name, offset, extent, _) in enumerate(walk_offsets(body))
               if body[offset:offset+3] == b'TID']
    retained = sha256()
    view, cursor = memoryview(body), 0
    for _, _, offset, extent, _ in sorted(records, key=lambda row: row[2]):
        require(cursor <= offset and extent >= 128, 'Kyoto nested raster span overlaps another')
        retained.update(view[cursor:offset])
        cursor = offset + extent
    retained.update(view[cursor:])
    return [records, retained.hexdigest()]


class KyotoOtherGalleryArchive(CompositeGalleryArchive):
    codec_id = ID

    def __init__(self, tables):
        self.tables = tables

    @lru_cache(maxsize=4)
    def table(self, part):
        pin, raw = self.tables[part]
        require(0 < len(raw) <= MAX_TABLE_BYTES and sha256(raw).hexdigest() == pin,
                'Kyoto graphics table changed')
        table = json.loads(raw)
        carriers, images = COUNTS[part]
        require(table['app_id'] == 589530 and table['part'] == part and len(table['parents']) == carriers
                and sum(len(entry[4][0]) for entry in table['parents']) == images, 'Unexpected Kyoto table scope')
        return table

    def validate_config(self, config):
        part = config.get('part')
        require(type(part) is int and part in self.tables and dict(config) == {
            'variant': VARIANT, 'part': part, 'table_sha256': self.tables[part][0]},
            'Select an exact Kyoto indexed graphics source')

    def inspect(self, source, config):
        self.validate_config(config)
        part = config['part']
        table = self.table(part)
        initial = digest(source)
        slots, cursor, (length, directory_sha) = directory(source)
        source.seek(0)
        count, _ = COUNTS[part]
        require(len(slots) == count and HEADER.unpack(exact(source, HEADER.size)) == (b'DW_PACK\0', 0, count, part)
                and length <= MAX_NATIVE_OUTPUT, 'Unexpected Kyoto stage archive shape')
        stock = initial == table['stock']
        result = []
        for ordinal, (slot, (name, extent, flag, packed_pin, layout)) in enumerate(zip(slots, table['parents'], strict=True)):
            check()
            require((slot.name, slot.expanded, slot.compressed, slot.offset) == (name, extent, flag, cursor)
                    and flag == 1, 'Kyoto native directory order, size or flags changed')
            cursor += slot.stored
            if not stock and packed_hash(source, slot) != packed_pin:
                require(layout[0] and stock_records(name, captured_member(source, slot)) == layout,
                        'Kyoto native texture header or graphics sidecar bytes changed')
            for logical, nested, offset, amount, _ in layout[0]:
                if logical is None:
                    result.append(ArchiveMember(f'member-{ordinal:05d}', name, amount, (ordinal, 0, amount, False)))
                else:
                    result.append(ArchiveMember(f'outer-{ordinal:05d}-leaf-{logical:05d}',
                        f'gallery/{ordinal:05d}/{logical:05d}-{portable(nested)}', amount, (ordinal, offset, amount, True)))
        require(cursor == length and len(result) == COUNTS[part][1] and digest(source) == initial,
                'Kyoto archive changed during inventory')
        return ArchiveIndex(self.codec_id, tuple(result), (length, initial, directory_sha))

    def rebuild(self, source, index, replacements, output, config):
        current = self.checked(source, index, config)
        members = {member.key: member for member in current.members}
        require(set(replacements) <= members.keys(), 'Unknown Kyoto graphics replacement')
        parents = self.table(config['part'])['parents']
        for key, stream in replacements.items():
            parent, offset, extent, _ = members[key].state
            expected, = (leaf[4] for leaf in parents[parent][4][0] if leaf[2:4] == [offset, extent])
            require(size(stream) == extent, 'Kyoto native replacement extent changed')
            stream.seek(0)
            require(sha256(read_exact(stream, 128)).hexdigest() == expected, 'Kyoto native replacement header changed')
            stream.seek(0)
        super().rebuild(source, current, replacements, output, config)
