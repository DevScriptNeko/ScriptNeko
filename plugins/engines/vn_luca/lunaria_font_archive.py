"""LUNARiA 1920 indexed font atlas archive.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import replace
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .archive import LucaPakCodec, _fail
from .kanon_font_archive import KanonFontArchive
from .loopers_pak import HASH_IMAGE_CONFIG, HEADER, DESCRIPTOR

ID = 'vn_luca:lunaria-font-pak'
CONFIG = {'variant': 'lunaria-font-cz2-frozen-header-xxh64-v1'}
COUNTS = {100: 12, 200: 12, 300: 12, 400: 12, 500: 12, 1100: 9, 1200: 9, 1300: 9}
MAX_WIDTH = 6144
MAX_HEIGHT = 3816
HEADER_SIZE = 18
PALETTE_END = HEADER_SIZE + 256 * 4


class LunariaFontArchive(KanonFontArchive):
    codec_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            _fail('config', 'Select the exact immutable LUNARiA font archive variant')

    def inspect(self, source, config):
        self.validate_config(config)
        native = self.legacy.inspect(source, HASH_IMAGE_CONFIG)
        metadata = native.state.metadata
        _, count, base, block, subdir, a, b, c, descriptors, flags = HEADER.unpack_from(metadata)
        if (COUNTS.get(base) != count or block != 2048 or any((subdir, a, b, c))
                or flags != 6 or descriptors != 1
                or DESCRIPTOR.unpack_from(metadata, HEADER.size)[:2] != (11, 8)):
            _fail('variant', 'Native LUNARiA type-11 font checksum archive metadata did not qualify')
        members = []
        for member in native.members:
            if member.size <= PALETTE_END or not member.name.startswith('opaque/'):
                _fail('variant', 'LUNARiA font member is not a native CZ2 atlas')
            head = self._read(source, member.state.offset, HEADER_SIZE)
            header, width, height, depth = unpack_from('<IHHH', head, 4)
            if (head[:4] != b'CZ2\0' or header != HEADER_SIZE or depth != 8
                    or not 1 <= width <= MAX_WIDTH or not 1 <= height <= MAX_HEIGHT):
                _fail('bounds', 'LUNARiA font member falls outside its exact geometric envelope')
            members.append(ArchiveMember(member.key, 'cz2-font/' + member.name[7:], member.size, member.state))
        values = tuple(members)
        return ArchiveIndex(self.codec_id, values, replace(native.state, members=values))

    def rebuild(self, source, index, replacements, output, config):
        canonical = self._checked(source, index, config)
        for key, replacement in replacements.items():
            member = canonical.member(key)
            if self._read(source, member.state.offset, PALETTE_END) != self._read(replacement, 0, PALETTE_END):
                _fail('variant', 'LUNARiA font edits must retain all native atlas header and palette bytes')
        return LucaPakCodec.rebuild(self, source, index, replacements, output, config)
