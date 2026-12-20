# SPDX-License-Identifier: GPL-3.0-only
"""Bounded Summer Pockets gallery variants with confirmed immutable metadata."""
from collections.abc import Mapping
from contextlib import ExitStack
from struct import unpack_from
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember
from .archive import (
    LucaPakCodec, _Entry, _Snapshot, _aliases, _fail, _length, _same
)
from .cz import CzImageCodec, MAX_BYTES
from .descriptor_view import DescriptorViewCodec, VARIANT


VIEW = {'variant': VARIANT, 'name_encoding': 'utf-8'}
BG = {'variant': 'summer-rb-1.4.2.1-background-cz4'}
SYS = {'variant': 'summer-rb-1.4.2.1-system2-cz1'}
FAMILIES = {
    BG['variant']: (522, 1, 7, ((3, 1), (11, 8), (1, 2)), b'CZ4\0', (28, 36), 32, 'cz4-v1'),
    SYS['variant']: (118, 63000, 6, ((3, 1), (11, 8)), b'CZ1\0', (28,), 8, 'cz1-v1'),
}


class SummerPocketImageArchive(LucaPakCodec):
    codec_id = 'vn_luca:summer-rb-fixed-gallery'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.viewer = SummerGalleryView(cancellation)
        self.images = CzImageCodec(cancellation)

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant'}
                or type(config['variant']) is not str or config['variant'] not in FAMILIES):
            _fail('config', 'Select a verified Summer Pockets background or system image archive')

    def inspect(self, source, config):
        self.validate_config(config)
        count, first, flags, descriptors, magic, headers, depth, _ = FAMILIES[config['variant']]
        original = self.viewer.inspect(source, VIEW)
        state = original.state
        if ((len(original.members), original.members[0].state.native_id, state.flags) != (count, first, flags)
                or state.block_size != 2048 or state.subdir_at
                or tuple((d.kind, d.width) for d in state.descriptors) != descriptors):
            _fail('variant', 'Summer Pockets gallery archive metadata differs from its qualified shape')
        for descriptor in state.descriptors:
            if descriptor.kind == 11:
                digest_at = descriptor.offset
            elif any(state.metadata[descriptor.offset:descriptor.offset + count * descriptor.width]):
                _fail('variant', 'Summer Pockets auxiliary gallery table must remain zero')

        entries = []
        for member in original.members:
            native = member.state
            self._validate_geometry(source, native, state, flags, magic, headers, depth)
            entries.append(ArchiveMember(member.key, member.name, member.size,
                                         _Entry(native.offset, native.length, native.ordinal, native.native_id)))

        members = tuple(entries)
        snapshot = _Snapshot(state.size, state.metadata, state.signature, state.block_size,
                             state.flags, False, members, state.table_at, digest_at)
        return ArchiveIndex(self.codec_id, members, snapshot)

    def _validate_geometry(self, source, native, state, flags, magic, headers, depth):
        if native.length < 36:
            _fail('variant', 'Summer Pockets gallery requires a positive CZ member span')
        prefix = self._read(source, native.offset, 36)
        size, width, height, marker = unpack_from('<IHHH', prefix, 4)
        if prefix[:4] != magic or size not in headers or marker != depth or not width or not height:
            _fail('variant', 'Summer Pockets gallery CZ type, geometry or native header changed')
        if flags == 7:
            start = state.optional_at + native.ordinal * 12
            crop = prefix[24:min(size, 32)].ljust(12, b'\0')
            if state.metadata[start:start + 12] != crop:
                _fail('variant', 'Summer Pockets gallery crop metadata differs from its native header')

    def rebuild(self, source, index, replacements, output, config):
        canonical = self._checked(source, index, config)
        if not isinstance(replacements, Mapping):
            _fail('stream', 'Summer Pockets gallery requires mapped replaceable CZ streams')
        checked = {}
        image_variant = self.image_format(config)
        with ExitStack() as resources:
            total = 0
            for key, replacement in replacements.items():
                member = canonical.member(key)
                length = _length(replacement)
                total += length
                if not 36 <= length <= MAX_BYTES or total > 4 * 1024**3:
                    _fail('limit', 'Summer Pockets gallery replacement exceeds its checked input budget')
                if _aliases(replacement, source) or _aliases(replacement, output):
                    _fail('stream', 'Summer Pockets gallery replacements require independent streams')
                original = self._read(source, member.state.offset, 36)
                end, = unpack_from('<I', original, 4)
                safe = resources.enter_context(TemporaryFile())
                raw = self._read(replacement, 0, length)
                if raw[:end] != original[:end]:
                    _fail('variant', 'Summer Pockets gallery replacement must preserve the native header')
                self.images._parse(raw, image_variant)
                safe.write(raw)
                if _length(replacement) != length:
                    _fail('conflict', 'Summer Pockets gallery replacement size changed during validation')
                checked[key] = safe
            super().rebuild(source, index, checked, output, config)


    @staticmethod
    def image_format(config):
        return FAMILIES[config['variant']][-1]


class SummerGalleryView(DescriptorViewCodec):
    """The first data slot may be unused when its member is appended."""

    def _admit_first_payload_gap(self, start, data_at):
        return start >= data_at
