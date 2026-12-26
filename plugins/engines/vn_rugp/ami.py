# SPDX-License-Identifier: GPL-3.0-only
"""Plain Amaterasu AMI containers written by xAMI. No script conversion.

Independent format implementation, checked against morkt/Muv-Luv-Ru (MIT),
https://github.com/morkt/Muv-Luv-Ru/tree/a729df637ed0d69493634c093fd1d6a620cfda22/xami
ami-archive.hpp, ami-reader.cc, ami-extract.tcc, xami-create.cc and xami-util.cc.
Only contiguous archives with a canonical directory are supported.
"""

from collections.abc import Mapping
from hashlib import sha256
from struct import Struct
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError


VARIANT = "amaterasu-ami-v1"
_HEADER = Struct("<4sIII")
_ENTRY = Struct("<IIII")
_MAX_COUNT = 100_000
_MAX_MEMBER = 64 * 1024**2
_MAX_ARCHIVE = 256 * 1024**2
_MAX_EXPANDED = 512 * 1024**2
_CHUNK = 1024**2


def _snapshot(stream, limit):
    try:
        stream.seek(0, 2)
        size = stream.tell()
        if type(size) is not int or not 0 < size <= limit:
            raise GameAssetError("limit", "AMI input is empty or too large")
        stream.seek(0)
        data = bytearray(size)
        for offset in range(0, size, _CHUNK):
            length = min(size - offset, _CHUNK)
            chunk = stream.read(length)
            if type(chunk) is not bytes or len(chunk) != length:
                raise GameAssetError("stream", "Incomplete AMI input")
            data[offset:offset + length] = chunk
        if stream.read(1) != b"":
            raise GameAssetError("stream", "AMI input changed while reading")
        return data
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "AMI requires seekable binary input") from error


def _emit(source, output, blocks):
    try:
        if source is output or output.tell() != 0 or output.seek(0, 2) != 0:
            raise GameAssetError("stream", "AMI needs separate empty output")
        position = 0
        for block in blocks:
            for offset in range(0, len(block), _CHUNK):
                chunk = bytes(block[offset:offset + _CHUNK])
                position += len(chunk)
                written = output.write(chunk)
                if type(written) is not int or written != len(chunk) or output.tell() != position:
                    raise GameAssetError("stream", "Incomplete AMI output")
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "AMI requires seekable binary output") from error


def _directory(data):
    if len(data) < _HEADER.size:
        raise GameAssetError("archive", "Truncated AMI header")
    magic, count, start, reserved = _HEADER.unpack_from(data)
    if magic != b"AMI\0" or reserved or not 0 < count <= _MAX_COUNT:
        raise GameAssetError("archive", "Unsupported AMI header")
    if start != _HEADER.size + count * _ENTRY.size or start > len(data):
        raise GameAssetError("archive", "Invalid AMI directory")
    entries = {}
    cursor, total = start, 0
    for row in _ENTRY.iter_unpack(memoryview(data)[_HEADER.size:start]):
        object_id, offset, size, packed = row
        key = f"{object_id:08x}"
        if not object_id or key in entries:
            raise GameAssetError("archive", "Missing or duplicate AMI object ID")
        total += size
        if not 0 < size <= _MAX_MEMBER or packed > _MAX_MEMBER or total > _MAX_EXPANDED:
            raise GameAssetError("limit", "AMI object exceeds size limits")
        if offset != cursor or cursor + (packed or size) > len(data):
            raise GameAssetError("archive", "Invalid AMI object range")
        cursor += packed or size
        entries[key] = row
    if cursor != len(data):
        raise GameAssetError("archive", "Unexpected trailing AMI data")
    return entries


def _stored(data, row):
    _, offset, size, packed = row
    return memoryview(data)[offset:offset + (packed or size)]


def _decode(data, row):
    stored = _stored(data, row)
    if not row[3]:
        return bytes(stored)
    decoder = zlib.decompressobj()
    try:
        raw = decoder.decompress(stored, row[2] + 1)
    except zlib.error as error:
        raise GameAssetError("archive", "Invalid AMI zlib stream") from error
    if len(raw) != row[2] or not decoder.eof or decoder.unused_data or decoder.unconsumed_tail:
        raise GameAssetError("archive", "AMI zlib stream does not match its directory entry")
    return raw


def _name(key, raw, packed):
    if len(raw) > 12:
        if packed and raw.startswith(b"GRP\0"):
            return key + ".grp"
        if not packed and raw.startswith(b"SCR\0"):
            return key + ".scr"
    return key + ".dat"


class AmiArchive:
    api_version = 1
    batch_read_api_version = 1
    codec_id = "vn_rugp:ami"
    version = "1.0.0"
    can_write = True

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant"}
                or type(config["variant"]) is not str or config["variant"] != VARIANT):
            raise GameAssetError("config", "AMI requires the explicit Amaterasu AMI variant")

    def inspect(self, source, config):
        self.validate_config(config)
        data = _snapshot(source, _MAX_ARCHIVE)
        members = tuple(
            ArchiveMember(key, _name(key, _decode(data, row), row[3]), row[2])
            for key, row in _directory(data).items()
        )
        return ArchiveIndex(self.codec_id, members, sha256(data).digest())

    def _checked(self, source, index, config):
        self.validate_config(config)
        data = _snapshot(source, _MAX_ARCHIVE)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not bytes or index.state != sha256(data).digest()):
            raise GameAssetError("source_changed", "AMI source or index changed")
        # Never use offsets or sizes supplied by a caller.
        rows = _directory(data)
        if (len(rows) != len(index.members)
                or any(member.key != key or member.size != row[2]
                       for member, (key, row) in zip(index.members, rows.items()))):
            raise GameAssetError("source_changed", "AMI directory changed")
        return data, rows

    @staticmethod
    def _member(data, rows, index, key):
        if type(key) is not str or key not in rows:
            raise GameAssetError("unknown_member", "Unknown AMI object ID")
        raw = _decode(data, rows[key])
        if index.member(key).name != _name(key, raw, rows[key][3]):
            raise GameAssetError("source_changed", "AMI member type changed")
        return raw

    def read_member(self, source, index, member_key, output, config):
        data, rows = self._checked(source, index, config)
        _emit(source, output, (self._member(data, rows, index, member_key),))

    def read_members(self, source, index, member_keys, open_output, config):
        if (type(member_keys) is not tuple or len(member_keys) > _MAX_COUNT
                or any(type(key) is not str for key in member_keys)
                or len(set(member_keys)) != len(member_keys) or not callable(open_output)):
            raise GameAssetError("contract", "AMI batch requires unique keys and an output factory")
        data, rows = self._checked(source, index, config)
        if not rows.keys() >= set(member_keys):
            raise GameAssetError("unknown_member", "Unknown AMI object ID")
        for key in member_keys:
            raw = self._member(data, rows, index, key)
            with open_output(key) as output:
                _emit(source, output, (raw,))
        del data
        self._checked(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        data, rows = self._checked(source, index, config)
        if not isinstance(replacements, Mapping) or len(replacements) > len(rows):
            raise GameAssetError("contract", "Expected a mapping of AMI replacement streams")
        streams = {}
        for key in replacements:
            if type(key) is not str or key not in rows or key in streams:
                raise GameAssetError("unknown_member", "Unknown or duplicate AMI object ID")
            stream = replacements[key]
            if stream is source or stream is output:
                raise GameAssetError("stream", "AMI replacement streams must be separate")
            streams[key] = stream

        cursor = _HEADER.size + len(rows) * _ENTRY.size
        directory = bytearray(data[:_HEADER.size])
        blocks = []
        total = 0
        for key, row in rows.items():
            object_id, _, size, packed = row
            stored = _stored(data, row)
            if key in streams:
                replacement = _snapshot(streams[key], _MAX_MEMBER)
                if _name(key, replacement, packed) != index.member(key).name:
                    raise GameAssetError("archive", "AMI replacement changes object type")
                if replacement != self._member(data, rows, index, key):
                    stored = zlib.compress(replacement, 9) if packed else replacement
                    size, packed = len(replacement), len(stored) if packed else 0
            total += size
            if packed > _MAX_MEMBER or total > _MAX_EXPANDED or cursor + len(stored) > _MAX_ARCHIVE:
                raise GameAssetError("limit", "AMI output exceeds size limits")
            directory.extend(_ENTRY.pack(object_id, cursor, size, packed))
            blocks.append(stored)
            cursor += len(stored)
        _emit(source, output, (bytes(directory), *blocks))
