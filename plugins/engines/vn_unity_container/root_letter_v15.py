"""Explicit Root Letter Unity 5.3.6p4 v15 Windows resource transport.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from struct import unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .archive import _size
from .serialized import ObjectRecord, SerializedArchiveCodec, Snapshot
from . import v15_wire

ID = 'vn_unity_container:root-letter-v15'
VARIANT = 'serialized-v15-536p4-windows64-v1'
VERSION = '5.3.6p4'
MAX_FILE = 64 * 1024 * 1024
MAX_PREFIX = 1024 * 1024
MAX_OBJECTS = 24_000


@dataclass(frozen=True)
class RootLetterSnapshot(Snapshot):
    digest: bytes


class RootLetterSerialized(SerializedArchiveCodec):
    codec_id = ID

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            raise GameAssetError('config', 'Select the explicit Root Letter Windows Unity v15 resource variant')

    def inspect(self, source, config):
        self.validate_config(config)
        self.check()
        size = _size(source)
        if not 20 <= size <= MAX_FILE:
            raise GameAssetError('bounds', 'Root Letter serialized resource exceeds its native file budget')
        initial = self.read(source, 0, 20)
        meta_size, declared, version, data_at = unpack_from('>4I', initial)
        if (version != 15 or declared != size or initial[16:20] != bytes(4)
                or not 0 < meta_size <= data_at - 20 <= MAX_PREFIX - 20 or data_at > size):
            raise GameAssetError('variant', 'Root Letter serialized v15 header differs from the qualified layout')
        prefix = self.read(source, 0, data_at)
        specification = {'metadata_size': meta_size, 'physical_bytes': size, 'data_offset': data_at}
        try:
            facts = v15_wire.parse(prefix, specification, prefix_limit=MAX_PREFIX, object_limit=MAX_OBJECTS)
        except v15_wire.Refusal as error:
            raise GameAssetError('metadata', 'Root Letter native metadata refused: ' + error.code) from error
        if facts['exact_unity_label'] != VERSION or facts['target'] != 19 or facts['type_trees_enabled']:
            raise GameAssetError('variant', 'Root Letter requires Unity5.3.6p4 v15 target19 without a type tree')
        rows = tuple(ObjectRecord(row[0], row[1], row[2], row[3], row[4], row[5], row[8], row[9])
                     for row in facts['all_numeric_object_rows'])
        digest = sha256()
        for block in self.blocks(source, 0, size):
            digest.update(block)
        if _size(source) != size or self.read(source, 0, data_at) != prefix:
            raise GameAssetError('conflict', 'Root Letter native source changed while inspecting')
        state = RootLetterSnapshot(size, 15, VERSION, 19, data_at, 20, prefix[20:20 + meta_size],
                                   prefix, rows, digest.digest())
        members = tuple(ArchiveMember(f'object-{row.ordinal:06d}', self.name(row), row.size, row) for row in rows)
        return ArchiveIndex(ID, members, state)
