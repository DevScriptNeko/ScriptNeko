# SPDX-License-Identifier: GPL-3.0-only
"""Additive indexed CZ2 font atlas archive contract, all metadata immutable."""

from collections.abc import Mapping
from dataclasses import replace
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .archive import _fail, LucaPakCodec
from .loopers_pak import LoopersPak, HASH_IMAGE_CONFIG, HEADER, DESCRIPTOR

CONFIG = {"variant": "kanon-font-cz2-frozen-header-xxh64-v1"}


class KanonFontArchive(LoopersPak):
    codec_id = "vn_luca:kanon-font-pak"

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.legacy = LoopersPak(cancellation)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            _fail("config", "Select the exact immutable Kanon font archive variant")

    def inspect(self, source, config):
        self.validate_config(config)
        old = self.legacy.inspect(source, HASH_IMAGE_CONFIG)
        _, count, base, block, subdir, a, b, c, descriptors, flags = HEADER.unpack_from(
            old.state.metadata
        )
        tables = tuple(
            DESCRIPTOR.unpack_from(old.state.metadata, HEADER.size + i * 6)[:2]
            for i in range(descriptors)
        )
        if (
            count != 13
            or base not in (100, 200, 300, 400, 500, 1100, 1200, 1300, 2100, 2200, 2300)
            or block != 2048
            or any((subdir, a, b, c))
            or flags != 6
            or tables not in (((10, 8),), ((11, 8),))
        ):
            _fail(
                "variant",
                "Kanon font archive metadata differs from the qualified layout",
            )
        members = []
        for member in old.members:
            prefix = self._read(source, member.state.offset, min(member.size, 18))
            if len(prefix) != 18 or prefix[:4] != b"CZ2\0":
                _fail("variant", "Kanon font member is not a native CZ2 atlas")
            header, width, height, depth = unpack_from("<IHHH", prefix, 4)
            if (
                header != 18
                or depth != 8
                or not 1 <= width <= 4096
                or not 1 <= height <= 4096
            ):
                _fail(
                    "variant",
                    "Kanon font atlas dimensions or indexed depth is unqualified",
                )
            if not member.name.startswith("opaque/"):
                _fail("variant", "Kanon font native member family changed")
            members.append(
                ArchiveMember(
                    member.key, "cz2-font/" + member.name[7:], member.size, member.state
                )
            )
        members = tuple(members)
        return ArchiveIndex(self.codec_id, members, replace(old.state, members=members))

    def rebuild(self, source, index, replacements, output, config):
        canonical = self._checked(source, index, config)
        for key, replacement in replacements.items():
            member = canonical.member(key)
            if self._read(source, member.state.offset, 18) != self._read(
                replacement, 0, 18
            ):
                _fail(
                    "variant",
                    "Kanon font edits must retain all native atlas header bytes",
                )
        return LucaPakCodec.rebuild(self, source, index, replacements, output, config)
