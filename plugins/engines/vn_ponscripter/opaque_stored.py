# SPDX-License-Identifier: GPL-3.0-only
"""Explicit stored-byte NSA variant; native name bytes are never decoded.

This is an additive codec for the same ScriptNeko engine package. It reuses
ScriptNeko's unchanged source/snapshot/writer implementation, not an external
engine implementation. No optional key table, filename-selected compression,
name conversion or format fallback is implemented.
"""
from collections.abc import Mapping
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import (
    NSAArchiveCodec, _Record, _Snapshot, MAX_ARCHIVE, MAX_INDEX, MAX_MEMBER,
)

VARIANT = 'nsa-stored-ordinal-byte-names-v1'
STANDARD_SUFFIXES = (b'.png', b'.jpg', b'.jpeg', b'.bmp', b'.webp')


class NSAStoredBytesCodec(NSAArchiveCodec):
    """Stored extents only; aliases are not native paths or decoded assets."""
    codec_id = 'vn_ponscripter:nsa-stored-ordinal'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the explicit ordinal stored-byte NSA variant')

    def inspect(self, source, config):
        self.validate_config(config)
        self._check()
        previous = source.tell()
        source.seek(0, 2)
        size = source.tell()
        source.seek(previous)
        if type(size) is not int or not 6 <= size <= MAX_ARCHIVE:
            raise GameAssetError('limit', 'Stored NSA source exceeds its native bounds')
        count, base = struct.unpack('>HI', self._read(source, 0, 6))
        if not 6 <= base <= min(size, MAX_INDEX):
            raise GameAssetError('index', 'Stored NSA directory extent is invalid')
        metadata = self._read(source, 0, base)
        position, total, members, spans = 6, 0, [], []
        for ordinal in range(count):
            self._check()
            end = metadata.find(b'\0', position, min(base, position + 1025))
            if end <= position or end + 14 > base:
                raise GameAssetError('index', 'Stored NSA byte-name record is incomplete')
            native_name = metadata[position:end]
            method, fields_at = metadata[end + 1], end + 2
            relative, stored, original = struct.unpack_from('>III', metadata, fields_at)
            offset = base + relative
            if stored > MAX_MEMBER or original > MAX_MEMBER:
                raise GameAssetError('limit', 'Stored NSA member exceeds its declared budget')
            if offset > size or stored > size - offset:
                raise GameAssetError('index', 'Stored NSA member extends outside its source')
            total += original
            if total > MAX_ARCHIVE:
                raise GameAssetError('limit', 'Stored NSA aggregate declaration exceeds its budget')
            # A standard ASCII suffix is a metadata label only. The image codec
            # and exact-source native qualification must independently prove it.
            suffix = next((item.decode('ascii') for item in STANDARD_SUFFIXES
                           if native_name.lower().endswith(item)), '')
            key = f'member-{ordinal:06d}'
            alias = f'nsa-stored/{key}{suffix}'
            supported = method == 0 and stored == original
            record = _Record(method, offset, stored, original, fields_at, supported)
            members.append(ArchiveMember(key, alias, original, record))
            if stored:
                spans.append((offset, offset + stored))
            position = fields_at + 12
        last = base
        for start, end in sorted(spans):
            self._check()
            if start < last:
                raise GameAssetError('index', 'Stored NSA member extents overlap')
            last = end
        members = tuple(members)
        return ArchiveIndex(self.codec_id, members, _Snapshot(size, base, metadata, members))

