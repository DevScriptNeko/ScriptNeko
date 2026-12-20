# SPDX-License-Identifier: GPL-3.0-only
"""LUCA CG pixels with immutable auxiliary metadata and native source links.

The uint16 auxiliary parameter is deliberately not assigned a guessed meaning.
This additive contract fixes geometry/header bytes and preserves all auxiliary
and underlay tables. Only ordinary offsets, lengths and raw XXH64 may change.
"""

from collections.abc import Mapping
from dataclasses import replace
from struct import unpack_from
from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .loopers_pak import LoopersPak, HEADER, DESCRIPTOR, HASH_IMAGE_CONFIG
from .archive import _fail

CONFIG = {"variant": "kanon-cg-immutable-aux-xxh64-v1"}


class KanonCgArchive(LoopersPak):
    codec_id = "vn_luca:kanon-cg-immutable-aux"
    config = CONFIG
    member_count = 143
    digest_type = 10
    height_max = 960
    auxiliary_max = 240

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.legacy = LoopersPak(cancellation)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != self.config:
            _fail("config", "Select the exact immutable LUCA CG auxiliary variant")

    def inspect(self, source, config):
        self.validate_config(config)
        old = self.legacy.inspect(source, HASH_IMAGE_CONFIG)
        metadata = old.state.metadata
        _, count, base, block, subdir, a, b, c, descriptors, flags = HEADER.unpack_from(
            metadata
        )
        tables = tuple(
            DESCRIPTOR.unpack_from(metadata, HEADER.size + 6 * i)
            for i in range(descriptors)
        )
        if (count, base, block, subdir, a, b, c, flags) != (
            self.member_count,
            1001,
            2048,
            0,
            0,
            0,
            0,
            6,
        ) or tuple((kind, width) for kind, width, _ in tables) != (
            (3, 1),
            (4, 2),
            (self.digest_type, 8),
            (1, 2),
        ):
            _fail("variant", "LUCA CG archive differs from its qualified table shape")
        offsets = {kind: offset for kind, _, offset in tables}
        links = {}
        members = []
        for member in old.members:
            self._check()
            ordinal = member.state.ordinal
            auxiliary = unpack_from("<H", metadata, offsets[4] + ordinal * 2)[0]
            link = unpack_from("<H", metadata, offsets[1] + ordinal * 2)[0]
            if metadata[offsets[3] + ordinal] != 0 or not 0 <= auxiliary <= self.auxiliary_max:
                _fail("variant", "LUCA CG immutable auxiliary shape is unqualified")
            if link:
                if link == member.state.native_id or not base <= link < base + count:
                    _fail(
                        "variant",
                        "LUCA CG source link is not an independent in-range layer",
                    )
                links[member.state.native_id] = link
            prefix = self._read(source, member.state.offset, min(28, member.size))
            if len(prefix) != 28 or prefix[:4] != b"CZ4\0":
                _fail(
                    "variant", "LUCA CG source must retain its native CZ4 image header"
                )
            header, width, height, depth = unpack_from("<IHHH", prefix, 4)
            if (
                header != 28
                or depth != 32
                or not 1 <= width <= 1280
                or not 1 <= height <= self.height_max
            ):
                _fail(
                    "variant", "LUCA CG source canvas or native header is unqualified"
                )
            if member.name.startswith("opaque/"):
                name = "cz4/" + member.name.removeprefix("opaque/")
            elif member.name.startswith("cz4/"):
                name = member.name
            else:
                _fail("variant", "LUCA CG source family changed")
            members.append(ArchiveMember(member.key, name, member.size, member.state))
        for start in links:
            seen, cursor = set(), start
            while cursor in links:
                if cursor in seen:
                    _fail("variant", "Cyclic LUCA CG underlay links are refused")
                seen.add(cursor)
                cursor = links[cursor]
        members = tuple(members)
        return ArchiveIndex(self.codec_id, members, replace(old.state, members=members))

class AirCgArchive(KanonCgArchive):
    """AIR keeps the auxiliary values verbatim and uses the type 11 digest."""
    codec_id = "vn_luca:air-cg-immutable-aux"
    config = {"variant": "air-cg-immutable-aux-xxh64-v1"}
    member_count = 164
    digest_type = 11
    height_max = 1777
    auxiliary_max = 1009
