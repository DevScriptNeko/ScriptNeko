# SPDX-License-Identifier: GPL-3.0-only
"""Exact Edo GAME6 catalogue with bounded native batch reads and stock rebuilds."""
from functools import lru_cache
from hashlib import sha256
import json

from plugins.vn_dwpack.archive import directory, exact
from plugins.vn_hakuoki_gallery.cl3_facts import walk_offsets
from plugins.vn_hakuoki_gallery.compact_dwpack import MAX_NATIVE_OUTPUT, captured_member
from plugins.vn_hakuoki_gallery.flat_gallery_archive import check, check_CL3_metadata_spans, digest, portable
from plugins.vn_hakuoki_gallery.native_gallery_profile_archive import CompositeGalleryArchive, require
from scriptneko.sdk import ArchiveIndex, ArchiveMember

from .game6_index_data import INDEX_TEXT
from .game6_index_pin import TABLE_SHA256


ID = "vn_hakuoki_edo_game6_index:exact-gallery-pac"
VARIANT = "hakuoki-edo-game6-stock-catalogue-v1"
STOCK = "879150cfb022d6e712221144a589caf55559fc8df3218df8084d29ba2fc7bdbf"
CPK = "60f662db1862547e80182bef953f43c54805234af94b43bbc93e5eacc7b8949d"
PARENTS = 421
LEAVES = 5012
CONFIG = {"variant": VARIANT, "table_sha256": TABLE_SHA256}


@lru_cache(maxsize=1)
def scope():
    raw = INDEX_TEXT.encode("utf-8")
    require(0 < len(raw) <= 2 * 1024**2 and sha256(raw).hexdigest() == TABLE_SHA256,
            "The exact Edo GAME6 catalogue changed")
    table = json.loads(raw)
    require(table["schema_version"] == 1 and table["app_id"] == 733340 and table["part"] == 6
            and table["stock_sha256"] == STOCK and table["cpk_sha256"] == CPK, "Unknown Edo GAME6 catalogue identity")
    parents = table["parents"]
    require(len(parents) == PARENTS and sum(len(item["leaves"]) for item in parents) == LEAVES,
            "The exact Edo GAME6 catalogue is incomplete")
    return tuple((item["name"], item["expanded"], item["packed_sha256"], tuple(tuple(row) for row in item["leaves"]))
                 for item in parents)


class EdoGame6Archive(CompositeGalleryArchive):
    codec_id = ID

    @staticmethod
    def validate_config(config):
        require(dict(config) == CONFIG, "Select the exact indexed Edo GAME6 gallery")

    def inspect(self, source, config):
        self.validate_config(config)
        catalogue = scope()
        original_digest = digest(source)
        slots, base, (length, directory_digest) = directory(source)
        require(len(slots) == PARENTS and length <= MAX_NATIVE_OUTPUT, "Unexpected Edo GAME6 archive shape")
        blocks = []
        cursor = base
        is_stock = original_digest == STOCK
        for ordinal, (slot, (name, expanded, packed_hash, leaves)) in enumerate(zip(slots, catalogue, strict=True)):
            check()
            require(slot.name == name and slot.expanded == expanded and slot.offset == cursor and slot.compressed == 1,
                    "Edo GAME6 parent order or extent changed")
            cursor += slot.stored
            if not is_stock:
                # Unchanged compressed parents can reuse the exact stock index.
                if packed_digest(source, slot.offset, slot.stored) != packed_hash:
                    check_output_parent(captured_member(source, slot), leaves)
            for logical, nested, offset, extent, _header in leaves:
                blocks.append(ArchiveMember(f"outer-{ordinal:05d}-leaf-{logical:05d}",
                    f"gallery/{ordinal:05d}/{logical:05d}-{portable(nested)}", extent, (ordinal, offset, extent, True)))
        require(cursor == length and len(blocks) == LEAVES and digest(source) == original_digest,
                "The indexed Edo GAME6 archive changed while reading it")
        return ArchiveIndex(self.codec_id, tuple(blocks), (length, original_digest, directory_digest))


def packed_digest(source, offset, amount):
    source.seek(offset)
    witness = sha256()
    while amount:
        width = min(amount, 1024**2)
        witness.update(exact(source, width))
        amount -= width
    return witness.hexdigest()


def check_output_parent(raw, admitted):
    check_CL3_metadata_spans(raw)
    observed = tuple((index, name, offset, extent, sha256(raw[offset:offset + 128]).hexdigest())
                     for index, (name, offset, extent, _) in enumerate(walk_offsets(raw))
                     if raw[offset:offset+3] == b"TID")
    require(observed == admitted, "Edo GAME6 rebuilt child geometry or native header changed")
