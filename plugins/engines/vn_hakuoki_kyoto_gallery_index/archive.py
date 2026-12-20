# SPDX-License-Identifier: GPL-3.0-only
"""Exact indexed archive adapter for the English Kyoto GAME2 character graphics."""
from functools import lru_cache
from hashlib import sha256
import json

from plugins.vn_dwpack.archive import HEADER, directory, exact
from plugins.vn_hakuoki_gallery.cl3_facts import walk_offsets
from plugins.vn_hakuoki_gallery.compact_dwpack import MAX_NATIVE_OUTPUT, captured_member
from plugins.vn_hakuoki_gallery.flat_gallery_archive import check, check_CL3_metadata_spans, digest, portable
from plugins.vn_hakuoki_gallery.native_gallery_profile_archive import CompositeGalleryArchive, require
from scriptneko.sdk import ArchiveIndex, ArchiveMember

ID = 'vn_hakuoki_kyoto_gallery_index:game2-gallery-pac'
VARIANT = 'hakuoki-kyoto-en-exact-game2-gallery-pac-v1'
MAX_TABLE_BYTES = 2 * 1024**2
STOCK_PARENTS = 254
STOCK_LEAVES = 3329


def stock_records(body):
    check_CL3_metadata_spans(body)
    records = []
    for i, (name, offset, extent, _) in enumerate(walk_offsets(body)):
        require(body[offset:offset+4] == b'TID\x90' and extent >= 128,
                'Unexpected Kyoto GAME2 child image signature')
        records.append([i, name, offset, extent, sha256(body[offset:offset+128]).hexdigest()])
    witness = sha256()
    end = 0
    for _, _, offset, extent, _ in sorted(records, key=lambda row: row[2]):
        require(end <= offset, 'Overlapping Kyoto GAME2 leaf extents')
        witness.update(memoryview(body)[end:offset])
        end = offset + extent
    witness.update(memoryview(body)[end:])
    return [records, witness.hexdigest()]


def packed_digest(source, slot):
    source.seek(slot.offset)
    result = sha256()
    for cursor in range(0, slot.stored, 1024**2):
        result.update(exact(source, min(1024**2, slot.stored-cursor)))
    return result.hexdigest()


class KyotoGame2Archive(CompositeGalleryArchive):
    codec_id = ID

    def __init__(self, catalogue, sha):
        self.catalogue = catalogue
        self.sha = sha

    @lru_cache(maxsize=1)
    def table(self):
        raw = self.catalogue
        require(0 < len(raw) <= MAX_TABLE_BYTES and sha256(raw).hexdigest() == self.sha,
                'Kyoto GAME2 source catalogue changed')
        table = json.loads(raw)
        require(table['app_id'] == 589530 and table['part'] == 2 and
                len(table['parents']) == STOCK_PARENTS and
                sum(len(parent[4][0]) for parent in table['parents']) == STOCK_LEAVES,
                'Invalid Kyoto GAME2 exact catalogue')
        return table

    def validate_config(self, config):
        require(dict(config) == {'variant': VARIANT, 'table_sha256': self.sha},
                'Select the exact indexed Kyoto GAME2 recipe')

    def inspect(self, source, config):
        self.validate_config(config)
        table = self.table()
        before = digest(source)
        slots, cursor, (length, directory_sha) = directory(source)
        source.seek(0)
        require(HEADER.unpack(exact(source,HEADER.size)) == (b'DW_PACK\0',0,STOCK_PARENTS,2) and
                len(slots) == STOCK_PARENTS and length <= MAX_NATIVE_OUTPUT, 'Unexpected Kyoto GAME2 shape')
        members = []
        is_stock = before == table['stock']
        for ordinal, (slot, (name, expanded, flag, packed_sha, child_table)) in enumerate(zip(slots,table['parents'],strict=True)):
            check()
            require((slot.name,slot.expanded,slot.compressed,slot.offset) == (name,expanded,flag,cursor) and flag == 1,
                    'Kyoto GAME2 physical directory changed')
            cursor += slot.stored
            if not is_stock and packed_digest(source,slot) != packed_sha:
                require(stock_records(captured_member(source,slot)) == child_table, 'Kyoto GAME2 CL3 structure changed')
            for logical, nested, offset, extent, header in child_table[0]:
                members.append(ArchiveMember(f'outer-{ordinal:05d}-leaf-{logical:05d}',
                    f'gallery/{ordinal:05d}/{logical:05d}-{portable(nested)}',extent,(ordinal,offset,extent,True)))
        require(cursor == length and len(members) == STOCK_LEAVES and digest(source) == before,
                'Kyoto GAME2 archive changed while reading')
        return ArchiveIndex(self.codec_id,tuple(members),(length,before,directory_sha))
