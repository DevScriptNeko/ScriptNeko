# SPDX-License-Identifier: GPL-3.0-only
"""Detached indexed conservative reader/writer for measured Edo GAME partitions."""
from functools import lru_cache
from hashlib import sha256
import json

from plugins.vn_dwpack.archive import directory, exact
from plugins.vn_hakuoki_gallery.cl3_facts import walk_offsets
from plugins.vn_hakuoki_gallery.compact_dwpack import MAX_NATIVE_OUTPUT, captured_member
from plugins.vn_hakuoki_gallery.flat_gallery_archive import check, check_CL3_metadata_spans, digest, portable
from plugins.vn_hakuoki_gallery.native_gallery_profile_archive import CompositeGalleryArchive, require
from scriptneko.sdk import ArchiveIndex, ArchiveMember


ID = "vn_hakuoki_edo_gallery_index:partition-gallery-pac"
VARIANT = "hakuoki-edo-exact-game-index-v1"
MAX_TABLE_BYTES = 2 * 1024**2


def encode_table(receipt):
    native = receipt["stock_binding"]
    table = {"app_id": receipt["app_id"], "part": receipt["part"], "stock": native["stock_sha256"],
             "cpk": native["cpk_sha256"], "count": receipt["carriers"], "parents": receipt["stock_native_metadata_index"]}
    return (json.dumps(table, ensure_ascii=False, separators=(",", ":"))+"\n").encode()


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
    observed = tuple((index, name, offset, extent, sha256(raw[offset:offset+128]).hexdigest())
                     for index, (name, offset, extent, _) in enumerate(walk_offsets(raw))
                     if raw[offset:offset+3] == b"TID")
    require(observed == admitted, "Edo gallery rebuilt child geometry or native header changed")


class EdoGalleryArchive(CompositeGalleryArchive):
    codec_id = ID

    def __init__(self, tables):
        self.tables = tables

    @lru_cache(maxsize=7)
    def table(self, part):
        expected, raw = self.tables[part]
        require(0 < len(raw) <= MAX_TABLE_BYTES and sha256(raw).hexdigest() == expected,
                "The exact Edo gallery catalogue changed")
        table = json.loads(raw)
        require(table["app_id"] == 733340 and table["part"] == part
                and len(table["parents"]) <= 8192
                and table["count"] == sum(len(parent[4]) for parent in table["parents"]),
                "Unknown Edo gallery catalogue identity")
        return table

    def validate_config(self, config):
        part = config.get("part")
        require(type(part) is int and part in self.tables and dict(config) == {
            "variant": VARIANT, "part": part, "table_sha256": self.tables[part][0]},
            "Select an exact Edo gallery catalogue")

    def inspect(self, source, config):
        self.validate_config(config)
        table = self.table(config["part"])
        original_digest = digest(source)
        slots, cursor, (length, directory_digest) = directory(source)
        require(len(slots) == len(table["parents"]) and length <= MAX_NATIVE_OUTPUT,
                "Unexpected Edo gallery archive shape")
        blocks = []
        is_stock = original_digest == table["stock"]
        for ordinal, (slot, (name, expanded, flag, packed_hash, leaves)) in enumerate(
                zip(slots, table["parents"], strict=True)):
            check()
            require(slot.name == name and slot.expanded == expanded and slot.offset == cursor
                    and slot.compressed == flag == 1, "Edo gallery parent order or extent changed")
            cursor += slot.stored
            if not is_stock and packed_digest(source, slot.offset, slot.stored) != packed_hash:
                # The exact writer does not expose non-image entries as edit targets.
                require(bool(leaves), "An unexposed Edo gallery member changed")
                if leaves[0][0] is None:
                    header = leaves[0][4]
                    require(header is not None, "Direct PNG resizing is outside this exact table")
                    raw = captured_member(source, slot)
                    require(sha256(raw[:128]).hexdigest() == header, "Direct Edo TID header changed")
                else:
                    check_output_parent(captured_member(source, slot), tuple(tuple(row) for row in leaves))
            for logical, nested, offset, extent, header in leaves:
                if logical is None:
                    if header is not None:
                        blocks.append(ArchiveMember(f"member-{ordinal:05d}", name, extent,
                                                    (ordinal, 0, extent, False)))
                else:
                    blocks.append(ArchiveMember(f"outer-{ordinal:05d}-leaf-{logical:05d}",
                        f"gallery/{ordinal:05d}/{logical:05d}-{portable(nested)}", extent,
                        (ordinal, offset, extent, True)))
        skipped_png = sum(leaf[4] is None for parent in table["parents"] for leaf in parent[4])
        require(cursor == length and len(blocks) == table["count"] - skipped_png
                and digest(source) == original_digest, "The indexed Edo gallery archive changed while reading it")
        return ArchiveIndex(self.codec_id, tuple(blocks), (length, original_digest, directory_digest))

    def rebuild(self, source, index, replacements, output, config):
        # Reject malformed replacement headers before the native writer starts.
        from plugins.vn_dwpack.archive import size
        from plugins.vn_hakuoki_gallery.compact_dwpack import read_exact

        fresh = self.checked(source, index, config)
        members = {member.key: member for member in fresh.members}
        table = self.table(config["part"])
        require(set(replacements) <= members.keys(), "Unknown Edo gallery edit target")
        for key, stream in replacements.items():
            member = members[key]
            ordinal, offset, amount, _ = member.state
            expected, = (row[4] for row in table["parents"][ordinal][4] if row[2:4] == [offset, amount])
            extent = size(stream)
            stream.seek(0)
            require(extent == amount and sha256(read_exact(stream, 128)).hexdigest() == expected,
                    "Edo gallery TID extent or header changed")
            stream.seek(0)
        super().rebuild(source, fresh, replacements, output, config)
