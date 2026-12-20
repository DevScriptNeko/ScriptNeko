# SPDX-License-Identifier: GPL-3.0-only
"""Extend the exact GAME7 TID catalogue with its one proven direct PNG."""
from hashlib import sha256

from plugins.vn_dwpack.archive import alias, directory, size
from plugins.vn_hakuoki_gallery.compact_dwpack import MAX_NATIVE_OUTPUT, captured_member, read_exact
from plugins.vn_hakuoki_gallery.flat_gallery_archive import check, digest, portable
from plugins.vn_hakuoki_gallery.native_gallery_profile_archive import CompositeGalleryArchive, require
from scriptneko.sdk import ArchiveIndex, ArchiveMember, RasterImageCodec

if __package__.endswith("hakuoki_edo_speakers"):
    from .remaining_gallery_archive import EdoGalleryArchive, check_output_parent, packed_digest
else:
    from .archive import EdoGalleryArchive, check_output_parent, packed_digest


ID = "vn_hakuoki_edo_gallery_index:partition-gallery-pac-raster"
PNG = "adv/parts/icon.png"
PNG_MAX = 32 * 1024**2
PNG_CONFIG = {"format": "png"}
PNGSHA = "cfbd06d01b807bb162dc22253cc9e4da45e9128664470c62b8f544ff0a84cfc2"
TABLE_PIN = "684107babe6c520cd1f5ecc33eb464a614c0c81384ccf5acbfae517f1e84efac"


def decode_png(raw):
    require(0 < len(raw) <= PNG_MAX and raw.startswith(b"\x89PNG\r\n\x1a\n"),
            "The exact Edo GAME7 icon is outside the native PNG bound")
    document = RasterImageCodec("resource_loose_raster:raster").decode(raw, PNG_CONFIG)
    require(len(document.frames) == 1, "The exact Edo GAME7 icon gained additional views")
    frame = document.frames[0]
    require((frame.frame_id, frame.width, frame.height) == ("0", 2048, 2048),
            "The Edo GAME7 direct PNG geometry changed")
    return frame


class EdoGame7RasterArchive(EdoGalleryArchive):
    codec_id = ID

    def validate_config(self, config):
        require(config.get("part") == 7 and config.get("table_sha256") == TABLE_PIN,
                "The direct Edo PNG belongs only to the exact GAME7 edition")
        super().validate_config(config)

    def inspect(self, source, config):
        self.validate_config(config)
        table = self.table(7)
        source_hash = digest(source)
        slots, cursor, (length, directory_hash) = directory(source)
        require(len(slots) == len(table["parents"]) == 986 and length <= MAX_NATIVE_OUTPUT,
                "Unexpected exact Edo GAME7 archive extent")
        is_stock = source_hash == table["stock"]
        members, direct_png = [], 0
        for ordinal, (slot, (name, expanded, flag, packed_hash, children)) in enumerate(
                zip(slots, table["parents"], strict=True)):
            check()
            png = name == PNG
            require(slot.name == name and slot.offset == cursor and slot.compressed == flag == 1,
                    "Edo GAME7 archive order or flags changed")
            require(0 < slot.expanded <= PNG_MAX if png else slot.expanded == expanded,
                    "Edo GAME7 native member size changed")
            cursor += slot.stored
            changed = not is_stock and packed_digest(source, slot.offset, slot.stored) != packed_hash
            if png:
                require(children == [[None, None, 0, expanded, None]], "Unverified Edo GAME7 PNG slot")
                if changed:
                    decode_png(captured_member(source, slot))
                else:
                    require(slot.expanded == expanded, "Stock Edo GAME7 PNG metadata changed")
                members.append(ArchiveMember(f"member-{ordinal:05d}", name, slot.expanded,
                                            (ordinal, 0, slot.expanded, False)))
                direct_png += 1
                continue
            if changed:
                require(bool(children), "An unexposed Edo GAME7 slot changed")
                if children[0][0] is None:
                    raw = captured_member(source, slot)
                    require(sha256(raw[:128]).hexdigest() == children[0][4], "Edo GAME7 direct TID header changed")
                else:
                    check_output_parent(captured_member(source, slot), tuple(tuple(row) for row in children))
            for logical, nested, offset, extent, header in children:
                require(header is not None, "Undeclared Edo GAME7 raster child")
                if logical is None:
                    members.append(ArchiveMember(f"member-{ordinal:05d}", name, extent, (ordinal, 0, extent, False)))
                else:
                    members.append(ArchiveMember(f"outer-{ordinal:05d}-leaf-{logical:05d}",
                        f"gallery/{ordinal:05d}/{logical:05d}-{portable(nested)}", extent,
                        (ordinal, offset, extent, True)))
        require(cursor == length and direct_png == 1 and len(members) == table["count"] == 2309
                and digest(source) == source_hash, "Edo GAME7 catalogue changed during inspection")
        return ArchiveIndex(self.codec_id, tuple(members), (length, source_hash, directory_hash))

    def rebuild(self, source, index, replacements, output, config):
        fresh = self.checked(source, index, config)
        members = {member.key: member for member in fresh.members}
        catalogue = self.table(7)
        require(set(replacements) <= members.keys(), "Unknown Edo GAME7 edit target")
        for key, stream in replacements.items():
            require(not alias(stream, source) and not alias(stream, output), "Edo GAME7 replacement aliases its archive")
            member = members[key]
            ordinal, offset, amount, nested = member.state
            extent = size(stream)
            stream.seek(0)
            if member.name == PNG:
                require(not nested and 0 < extent <= PNG_MAX, "Unqualified Edo GAME7 PNG edit")
                decode_png(read_exact(stream, extent))
            else:
                exact_header, = (row[4] for row in catalogue["parents"][ordinal][4] if row[2:4] == [offset, amount])
                require(extent == amount and sha256(read_exact(stream, 128)).hexdigest() == exact_header,
                        "Edo GAME7 TID extent or header changed")
            stream.seek(0)
        CompositeGalleryArchive.rebuild(self, source, fresh, replacements, output, config)
