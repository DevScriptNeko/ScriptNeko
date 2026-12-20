# SPDX-License-Identifier: GPL-3.0-only
"""Private OPUS physical index; public image members retain the standard cap.

The scoped metadata parser retains every physical record and opaque byte. Only
Texture2D objects become public members. This is not a general cap increase.
"""
from dataclasses import dataclass
from hashlib import sha256
import struct
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .serialized import (SerializedArchiveCodec, Reader, ObjectRecord, Snapshot,
                         MAX_FILE, MAX_META, MAX_OBJECT, fail)
from .archive import _size
from .freeze import configuration as capture_configuration

UNITY = '2020.3.35f1'
PRIVATE_RECORDS = 200000

@dataclass(frozen=True)
class PrivateSnapshot(Snapshot):
    source_sha256: bytes

class OpusPrivateSerialized(SerializedArchiveCodec):
    codec_id = 'vn_unity_container:opus-private-texture-records'

    def inspect(self, source, config):
        try:
            config = capture_configuration(config)
        except ValueError as error:
            raise GameAssetError("config", "SerializedFile configuration cannot be captured safely") from error
        self.validate_config(config)
        if config["unity_version"] != UNITY:
            fail("variant", "Private OPUS metadata requires its exact Unity player label")
        self.check()
        size = _size(source)
        if not 20 <= size <= MAX_FILE:
            fail("limit", "SerializedFile source exceeds16GiB or lacks its header")
        initial = self.read(source, 0, 20)
        metadata_size, file32, version, data32 = struct.unpack_from(">4I", initial)
        if version != 22 or initial[16] != 0 or initial[17:20] != b"\0\0\0":
            fail("variant", "Private OPUS metadata requires a v22 little-endian player file")
        header_size = 20
        if version == 22:
            extension = self.read(source, 20, 28)
            metadata_size, declared, data_offset, reserved = struct.unpack(">IQQQ", extension)
            header_size = 48
            if metadata_size <= 0 or reserved != 0:
                fail("variant", "Unknown large SerializedFile header")
        else:
            declared, data_offset = file32, data32
        if (declared != size or not 1 <= metadata_size <= MAX_META
                or not header_size + metadata_size <= data_offset <= size
                or data_offset > MAX_META + 65536):
            fail("bounds", "SerializedFile header, metadata or body bounds are inconsistent")
        metadata = self.read(source, header_size, metadata_size)
        prefix = self.read(source, 0, data_offset)
        reader = Reader(metadata, header_size)
        try:
            unity_version = reader.zero_string(64).decode("ascii", "strict")
        except UnicodeError as error:
            raise GameAssetError("variant", "SerializedFile Unity version must be explicit ASCII") from error
        if unity_version != config["unity_version"]:
            fail("variant", "SerializedFile Unity version differs from the pinned configuration")
        target = reader.number("i")
        if target not in (5, 19):
            fail("variant", "Only Windows player metadata is admitted; editor layouts remain opaque")
        trees = reader.boolean()
        classes = []
        def serialized_type(reference=False):
            self.check()
            class_id = reader.number("i")
            reader.boolean()  # stripped-type bit is retained in raw metadata
            script_index = reader.number("h")
            if (reference and script_index >= 0) or (not reference and class_id == 114):
                reader.take(16)
            reader.take(16)  # original type hash, opaque and unchanged
            if trees:
                nodes, strings = reader.count(), reader.count(MAX_META)
                previous = 0
                for ordinal in range(nodes):
                    node = reader.take(32 if version >= 19 else 24)
                    level = node[2]
                    if level > 64 or (ordinal == 0 and level != 0) or (ordinal and level > previous + 1):
                        fail("metadata", "SerializedFile type-tree hierarchy exceeds the admitted bound")
                    previous = level
                reader.take(strings)
                if version >= 21:
                    if reference:
                        for _ in range(3):
                            reader.zero_string()
                    else:
                        reader.take(4 * reader.count())
            return class_id
        for _ in range(reader.count()):
            classes.append(serialized_type())
        records, path_ids, extents = [], set(), []
        object_count = reader.count(PRIVATE_RECORDS)
        for ordinal in range(object_count):
            self.check()
            reader.align()
            path_id = reader.number("q")
            offset_field = header_size + reader.pos
            relative = reader.number("Q" if version == 22 else "I")
            size_field = header_size + reader.pos
            count, type_id = reader.number("I"), reader.number("i")
            if (path_id in path_ids or not 0 <= type_id < len(classes) or count > MAX_OBJECT
                    or relative > size - data_offset or count > size - data_offset - relative):
                fail("bounds", "SerializedFile object identity/type/extent exceeds the admitted bounds")
            path_ids.add(path_id)
            record = ObjectRecord(ordinal, path_id, classes[type_id], type_id, relative, count, offset_field, size_field)
            records.append(record)
            if count:
                extents.append((relative, relative + count))
        extents.sort()
        if any(left[1] > right[0] for left, right in zip(extents, extents[1:])):
            fail("overlap", "Aliased or overlapping serialized objects are refused")
        for _ in range(reader.count()):
            reader.take(4)
            reader.align()
            reader.take(8)
        for _ in range(reader.count()):
            reader.zero_string()
            reader.take(20)
            reader.zero_string()
        if version >= 20:
            for _ in range(reader.count()):
                serialized_type(reference=True)
        reader.zero_string(65536)
        if reader.pos != len(metadata):
            fail("metadata", "Unknown bytes remain in the SerializedFile metadata table")
        digest = sha256()
        for body in self.blocks(source, 0, size):
            digest.update(body)
        if _size(source) != size:
            fail("conflict", "Private OPUS source size changed during capture")
        state = PrivateSnapshot(size, version, unity_version, target, data_offset, header_size, metadata, prefix, tuple(records), digest.digest())
        members = tuple(ArchiveMember(f"object-{record.ordinal:06d}", self.name(record), record.size, record) for record in records if record.class_id == 28)
        return ArchiveIndex(self.codec_id, members, state)

