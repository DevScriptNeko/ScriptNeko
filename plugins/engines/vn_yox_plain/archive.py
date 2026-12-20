# SPDX-License-Identifier: GPL-3.0-only
"""ADV+++ terminal-index YOX with key-zero ordinary zlib members."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os
from struct import Struct
import tempfile
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .sce import MAGIC as SCE

ID = 'vn_yox_plain:yox'
VARIANT = 'advppp-yox-terminal-zlib-key-zero-v1'
SIGNATURE = b'YOX\0\0\0\0\0'
ZLIB = b'YOX\0\2\0\0\0'
HEADER = Struct('<8sII')
RECORD = Struct('<IIII')
PAIR = Struct('<II')
MAX_SOURCE = 2**32 - 1
MAX_DATA = 32 * 1024**2
CHUNK = 256 * 1024
ALIGN = 2048
MAX_COUNT = 10000
MARKERS = {'script': SCE, 'image': b'BM'}


def fail(code, message):
    raise GameAssetError(code, message)


def size(stream):
    offset = stream.tell()
    stream.seek(0, 2)
    result = stream.tell()
    stream.seek(offset)
    return result


def aliases(a, b):
    if a is b:
        return True
    try:
        return os.path.samestat(os.fstat(a.fileno()), os.fstat(b.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


def read(source, at, count):
    source.seek(at)
    raw = source.read(count)
    if type(raw) is not bytes or len(raw) != count:
        fail('truncated', 'YOX archive ended before its declared extent')
    return raw


def write(output, data):
    if output.write(data) != len(data):
        fail('stream', 'YOX destination rejected native bytes')


@dataclass(frozen=True)
class Entry:
    index_at: int
    at: int
    stored: int
    plain: bool


@dataclass(frozen=True)
class Layout:
    directory: int
    wire: bytes


class YoxArchive:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, check=lambda: None):
        self.check = check

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'kind'}
                or config['variant'] != VARIANT or config['kind'] not in MARKERS):
            fail('config', 'Select the plain key-zero YOX archive and explicit resource kind')

    def preview(self, source, position, stored, marker):
        if stored < 17:
            return None
        head = read(source, position, 16)
        if head[:8] != ZLIB:
            return None
        amount, reserved = PAIR.unpack_from(head, 8)
        if reserved or not len(marker) <= amount <= MAX_DATA:
            return None
        compressed = read(source, position + 16, min(stored - 16, 4096))
        try:
            prefix = zlib.decompressobj().decompress(compressed, len(marker))
        except zlib.error as error:
            raise GameAssetError('layout', 'YOX compressed header is invalid') from error
        return amount if prefix == marker else None

    def inspect(self, source, config):
        self.validate_config(config)
        end = size(source)
        if not HEADER.size <= end <= MAX_SOURCE:
            fail('limit', 'YOX archive exceeds its native byte bounds')
        signature, directory, count = HEADER.unpack(read(source, 0, HEADER.size))
        if (signature != SIGNATURE or not 1 <= count <= MAX_COUNT or not ALIGN <= directory <= end
                or directory % ALIGN or end - directory != 28 * count):
            fail('layout', 'YOX requires the exact aligned terminal-index representation')
        wire = read(source, directory, end - directory)
        ranges, entries = [], []
        kind = config['kind']
        marker = MARKERS[kind]
        for i in range(count):
            self.check()
            record = RECORD.size * i
            at, stored, level, key = RECORD.unpack_from(wire, record)
            if (key or level != 9 or not 0 < stored <= MAX_DATA or at % 32
                    or not ALIGN <= at <= directory - stored):
                fail('variant', 'YOX member requires unsupported encryption, compression, or layout')
            logical = self.preview(source, at, stored, marker)
            if logical is None:
                name = f'opaque/{i:05d}.dat'
            else:
                suffix = 'sce' if kind == 'script' else 'bmp'
                name = f'{kind}s/{i:05d}.{suffix}'
            entries.append(ArchiveMember(f'record-{i:05d}', name, logical or stored,
                                         state=Entry(record, at, stored, logical is not None)))
            ranges.append((at, at + stored))
        ranges.sort()
        if any(end > start for (_, end), (start, _) in zip(ranges, ranges[1:])):
            fail('layout', 'YOX native member extents overlap')
        return ArchiveIndex(ID, tuple(entries), Layout(directory, wire))

    def current(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state
                or any(a.state != b.state for a, b in zip(fresh.members, index.members, strict=True))):
            fail('snapshot', 'YOX archive directory or resources changed')
        return fresh

    def blocks(self, source, offset, count):
        while count:
            self.check()
            block = read(source, offset, min(count, CHUNK))
            yield block
            offset += len(block)
            count -= len(block)

    def transfer(self, source, offset, count, output=None):
        h = sha256()
        for block in self.blocks(source, offset, count):
            h.update(block)
            if output is not None:
                write(output, block)
        return h.digest()

    def decoded(self, source, member, config):
        state = member.state
        if not state.plain:
            fail('variant', 'YOX opaque member has no qualified decoder')
        header = read(source, state.at, 16)
        if header != HEADER.pack(ZLIB, member.size, 0):
            fail('snapshot', 'YOX native compression header changed')
        stream = zlib.decompressobj()
        output = bytearray()
        try:
            for block in self.blocks(source, state.at + 16, state.stored - 16):
                output.extend(stream.decompress(block, member.size - len(output) + 1))
                if len(output) > member.size or stream.unconsumed_tail or stream.unused_data:
                    fail('layout', 'YOX zlib stream exceeds its declared extent')
        except zlib.error as error:
            raise GameAssetError('layout', 'YOX member has an invalid zlib stream') from error
        if len(output) != member.size or not stream.eof or not output.startswith(MARKERS[config['kind']]):
            fail('layout', 'YOX zlib member does not match the qualified native resource')
        return bytes(output)

    def payload(self, source, member, config):
        if member.state.plain:
            return self.decoded(source, member, config)
        return b''.join(self.blocks(source, member.state.at, member.state.stored))

    def read_member(self, source, index, key, output, config):
        if aliases(source, output):
            fail('stream', 'YOX destination aliases its native source')
        member = self.current(source, index, config).member(key)
        raw = self.payload(source, member, config)
        for i in range(0, len(raw), CHUNK):
            write(output, raw[i:i + CHUNK])
        self.current(source, index, config)

    def read_members(self, source, index, keys, open_output, config):
        if (type(keys) is not tuple or len(keys) > MAX_COUNT or any(type(key) is not str for key in keys)
                or len(keys) != len(set(keys)) or not callable(open_output)):
            fail('contract', 'YOX extraction requires a bounded unique member batch')
        fresh = self.current(source, index, config)
        members = {m.key: m for m in fresh.members}
        if not set(keys) <= members.keys():
            fail('key', 'YOX extraction references an unknown resource')
        for key in keys:
            member = members[key]
            raw = self.payload(source, member, config)
            with open_output(key) as output:
                if aliases(source, output):
                    fail('stream', 'YOX destination aliases its native source')
                for i in range(0, len(raw), CHUNK):
                    write(output, raw[i:i + CHUNK])
            if self.payload(source, member, config) != raw:
                fail('conflict', 'YOX native member changed during extraction')
        self.current(source, fresh, config)

    def rebuild(self, source, index, replacements, output, config):
        if not isinstance(replacements, Mapping) or aliases(source, output) or size(output):
            fail('stream', 'YOX rebuild requires independent streams and an empty output')
        fresh = self.current(source, index, config)
        state = fresh.state
        directory = bytearray(state.wire)
        position = state.directory
        with tempfile.TemporaryFile(mode='w+b') as staged:
            for key, stream in replacements.items():
                member = fresh.member(key)
                if not member.state.plain or aliases(source, stream) or aliases(output, stream):
                    fail('stream', 'YOX replacement must be a distinct qualified resource')
                count = size(stream)
                if not 0 < count <= MAX_DATA:
                    fail('limit', 'YOX replacement exceeds its native size bound')
                candidate = b''.join(self.blocks(stream, 0, count))
                if not candidate.startswith(MARKERS[config['kind']]):
                    fail('variant', 'YOX replacement has the wrong native resource signature')
                if candidate == self.decoded(source, member, config):
                    continue
                wrapped = HEADER.pack(ZLIB, len(candidate), 0) + zlib.compress(candidate, 9)
                next_position = (position + len(wrapped) + ALIGN - 1) // ALIGN * ALIGN
                if len(wrapped) > MAX_DATA or next_position + len(directory) > MAX_SOURCE:
                    fail('limit', 'YOX native rebuilt size exceeds its format bound')
                PAIR.pack_into(directory, member.state.index_at, position, len(wrapped))
                write(staged, wrapped)
                write(staged, b'\0' * (next_position - position - len(wrapped)))
                position = next_position
            self.current(source, fresh, config)
            count = state.directory - HEADER.size
            witness = self.transfer(source, HEADER.size, count)
            write(output, HEADER.pack(SIGNATURE, position, len(fresh.members)))
            if self.transfer(source, HEADER.size, count, output) != witness:
                fail('conflict', 'YOX native body changed during rebuilding')
            self.transfer(staged, 0, position - state.directory, output)
            write(output, bytes(directory))
            self.current(source, fresh, config)
