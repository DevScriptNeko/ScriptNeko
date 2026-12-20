# SPDX-License-Identifier: GPL-3.0-only
"""Exact Summer Pockets CZ2 atlas carriers with fixed palettes and geometry."""
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import replace
from struct import unpack_from
from tempfile import TemporaryFile

from scriptneko.sdk import ArchiveIndex
from .archive import HASH_VARIANT, LucaPakCodec, _aliases, _fail, _length
from .cz import MAX_BYTES
from .kanon_font import KanonFontImage, VARIANT


ID = 'vn_luca:summer-rb-existing-font-atlases'
CONFIG = {'variant': 'summer-rb-1.4.2.1-frozen-cz2-atlases'}
ARCHIVE = {'variant': HASH_VARIANT, 'name_encoding': 'utf-8'}
COUNTS = dict.fromkeys((100, 200, 300, 400, 500), 17) | dict.fromkeys((1100, 1200, 1300, 2100, 2200, 2300), 13) | dict.fromkeys((2600, 2700, 2800, 2900, 3000), 3)
PALETTE_END = 18 + 1024


class SummerFontArchive(LucaPakCodec):
    codec_id = ID
    version = '1.0.0'

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.native = LucaPakCodec(cancellation)
        self.image = KanonFontImage(cancellation)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            _fail('config', 'Select the exact Summer Pockets palette-locked CZ2 font archive')

    def inspect(self, source, config):
        self.validate_config(config)
        index = self.native.inspect(source, ARCHIVE)
        state = index.state
        if (not index.members or state.block_size != 2048 or state.unknown_padding
                or COUNTS.get(index.members[0].state.native_id) != len(index.members)):
            _fail('variant', 'Not a qualified Summer Pockets atlas carrier and index shape')
        for member in index.members:
            if not PALETTE_END + 12 <= member.size <= MAX_BYTES:
                _fail('bounds', 'Summer Pockets CZ2 atlas is outside its encoded byte budget')
            self.validate_header(self._read(source, member.state.offset, PALETTE_END))
        return ArchiveIndex(self.codec_id, index.members, replace(state, members=index.members))

    @staticmethod
    def validate_header(raw):
        size, width, height, depth = unpack_from('<IHHH', raw, 4)
        palette = raw[18:]
        if (raw[:4] != b'CZ2\0' or size != 18 or depth != 8 or not 1 <= width <= 6144 or not 1 <= height <= 4393
                or any(len(set(palette[component::4])) != 1 for component in range(3))):
            _fail('variant', 'Not a fixed Summer Pockets CZ2 indexed alpha atlas')

    def rebuild(self, source, index, replacements, output, config):
        canonical = self._checked(source, index, config)
        if not isinstance(replacements, Mapping):
            _fail('stream', 'Summer Pockets font changes need a replacement mapping')
        protected = {}
        with ExitStack() as stack:
            for key, replacement in replacements.items():
                member = canonical.member(key)
                size = _length(replacement)
                if not PALETTE_END + 12 <= size <= MAX_BYTES:
                    _fail('limit', 'Summer Pockets CZ2 replacement exceeds its bounded byte extent')
                if _aliases(replacement, source) or _aliases(replacement, output):
                    _fail('stream', 'Summer Pockets font edits need independent streams')
                raw = self._read(replacement, 0, size)
                if raw[:PALETTE_END] != self._read(source, member.state.offset, PALETTE_END):
                    _fail('variant', 'Summer Pockets fonts require unchanged native atlas header and palette')
                self.image._parse(raw, VARIANT)
                saved = stack.enter_context(TemporaryFile())
                saved.write(raw)
                protected[key] = saved
            super().rebuild(source, index, protected, output, config)
