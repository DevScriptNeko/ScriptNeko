"""Independent NSA field reader and raw-member writer using public SDK streams.

SPDX-License-Identifier: GPL-3.0-only
Original MIT notice retained in LICENSE; batch/cursor guards are GPL additions.

Format facts: sekaiproject/ponscripter-fork at
4f887b86be6dc3e232a20a0527d6264924641bdb, SarReader.cpp and DirectReader.cpp.
Their GPL-2.0-or-later implementation is not copied or translated here.
Only plain metadata and method-zero, non-plugin members are decoded.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct
import os

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

VARIANT = 'plain-nsa-raw-v1'
CHUNK = 65536
MAX_INDEX = 32 * 1024**2
MAX_MEMBER = 256 * 1024**2
MAX_ARCHIVE = 16 * 1024**3


def _fail(code, message):
    raise GameAssetError(code, message)


def _size(stream):
    try:
        previous = stream.tell()
        stream.seek(0, 2)
        result = stream.tell()
        stream.seek(previous)
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'NSA requires seekable binary streams') from error
    if type(result) is not int or result < 0:
        _fail('stream', 'Invalid NSA stream length')
    return result


def _aliases(first, second):
    if first is second:
        return True
    try:
        left,right=os.fstat(first.fileno()),os.fstat(second.fileno())
        return bool(left.st_ino and (left.st_dev,left.st_ino)==(right.st_dev,right.st_ino))
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def _write(stream, block):
    try:
        if stream.write(block) != len(block):
            _fail('stream', 'NSA output rejected a complete block')
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'NSA requires a writable binary output') from error


@dataclass(frozen=True)
class _Record:
    method: int
    offset: int
    stored: int
    original: int
    fields_at: int
    raw_supported: bool


@dataclass(frozen=True)
class _Snapshot:
    size: int
    base: int
    metadata: bytes
    members: tuple


class NSAArchiveCodec:
    api_version = 1
    codec_id = 'vn_ponscripter:nsa'
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1
    sar_layout = False

    def __init__(self, cancellation=None):
        self.cancellation = cancellation

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            _fail('config', 'NSA requires the explicit plain-nsa-raw-v1 variant')

    def _blocks(self, stream, offset, length):
        try:
            position=offset
            while length:
                self._check()
                stream.seek(position)
                requested = min(CHUNK, length)
                block = stream.read(requested)
                if type(block) is not bytes or not 0 < len(block) <= requested:
                    _fail('truncated', 'NSA source is truncated or not a bounded binary stream')
                length -= len(block)
                position += len(block)
                yield block
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'NSA source cannot be read') from error

    def _read(self, stream, offset, length):
        return b''.join(self._blocks(stream, offset, length))

    def inspect(self, source, config):
        self.validate_config(config)
        self._check()
        size = _size(source)
        if not 6 <= size <= MAX_ARCHIVE:
            _fail('limit', 'NSA archive length is outside its supported budget')
        count, base = struct.unpack('>HI', self._read(source, 0, 6))
        if not 6 <= base <= min(size, MAX_INDEX):
            _fail('index', 'NSA directory offset is invalid or exceeds 32 MiB')
        metadata = self._read(source, 0, base)
        position, members, ranges = 6, [], []
        for ordinal in range(count):
            self._check()
            end = metadata.find(b'\0', position, min(base, position + 1025))
            if end <= position or end + (9 if self.sar_layout else 14) > base:
                _fail('index', 'NSA member name or metadata is truncated')
            try:
                name = metadata[position:end].decode('cp932', errors='strict').replace('\\', '/')
            except UnicodeError as error:
                raise GameAssetError('encoding', 'NSA names require plain CP932') from error
            if self.sar_layout:
                method = 0
                fields_at = end + 1
                relative, stored = struct.unpack_from('>II', metadata, fields_at)
                original = stored
            else:
                method = metadata[end + 1]
                fields_at = end + 2
                relative, stored, original = struct.unpack_from('>III', metadata, fields_at)
            offset = base + relative
            if stored > MAX_MEMBER or original > MAX_MEMBER:
                _fail('limit', 'NSA member exceeds 256 MiB')
            if offset > size or stored > size - offset:
                _fail('index', 'NSA member range extends outside the archive')
            # The engine can select a codec by extension even with method zero.
            supported = method == 0 and name.rsplit('.', 1)[-1].casefold() not in {'spb', 'nbz'}
            if supported and stored != original:
                _fail('variant', 'Raw NSA member lengths differ; transformed variants are unsupported')
            record = _Record(method, offset, stored, original, fields_at, supported)
            members.append(ArchiveMember(f'member-{ordinal:06d}', name, original, record))
            if stored:
                ranges.append((offset, offset + stored))
            position = fields_at + (8 if self.sar_layout else 12)
        # Unknown bytes between the directory and data are retained verbatim.
        previous_end = base
        for start, end in sorted(ranges):
            if start < previous_end:
                _fail('index', 'NSA member payload ranges overlap')
            previous_end = end
        members = tuple(members)
        return ArchiveIndex(self.codec_id, members, _Snapshot(size, base, metadata, members))

    def _checked(self, source, index, config):
        self.validate_config(config)
        self._check()
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Snapshot or index.members is not index.state.members):
            _fail('index', 'NSA requires its original inspected index')
        state = index.state
        if (type(state.size) is not int or not 6 <= state.size <= MAX_ARCHIVE
                or type(state.base) is not int or not 6 <= state.base <= min(state.size, MAX_INDEX)
                or type(state.metadata) is not bytes or len(state.metadata) != state.base):
            _fail('index', 'NSA recorded metadata extent is invalid')
        if _size(source) != state.size or self._read(source, 0, state.base) != state.metadata:
            _fail('conflict', 'NSA source metadata changed after inspection')
        # Re-enter the actual codec's inspector: NBZ subclasses add native
        # constraints. ArchiveMember equality deliberately excludes its state.
        canonical = self.inspect(source, config)
        if (state != canonical.state or len(index.members) != len(canonical.members)
                or any(type(a.state) is not _Record
                       or any(type(value) is not int for value in
                              (a.state.method, a.state.offset, a.state.stored,
                               a.state.original, a.state.fields_at))
                       or type(a.state.raw_supported) is not bool or a.state != b.state
                       for a, b in zip(index.members, canonical.members))):
            _fail('index', 'NSA derived records no longer match the canonical native directory')
        return state

    @staticmethod
    def _require_raw(member):
        if not member.state.raw_supported:
            _fail('unsupported', 'NSA compressed, plugin or unknown member codecs are unsupported')

    @staticmethod
    def _output(output):
        if _size(output) != 0 or output.tell() != 0:
            _fail('stream', 'NSA output must be a fresh empty stream')
        _write(output, b'')

    def read_member(self, source, index, member_key, output, config):
        self._checked(source, index, config)
        member = index.member(member_key)
        self._require_raw(member)
        if _aliases(source, output):
            _fail('stream', 'NSA source and output must be separate')
        self._output(output)
        for block in self._blocks(source, member.state.offset, member.state.stored):
            _write(output, block)
        self._checked(source, index, config)

    def _batch_require(self,member):
        self._require_raw(member)

    def _batch_blocks(self,source,record):
        yield from self._blocks(source,record.offset,record.stored)

    def _body_digest(self,source,size):
        digest=sha256()
        for raw in self._blocks(source,0,size):digest.update(raw)
        if _size(source)!=size:_fail('conflict','NSA source size changed during batch proof')
        return digest.digest()

    def read_members(self,source,index,keys,open_output,config):
        if not isinstance(config,Mapping):_fail('config','NSA batch requires its exact variant')
        copied={}
        for n,key in enumerate(config):
            if n or type(key) is not str or key!='variant':_fail('config','NSA batch accepts one fixed variant')
            value=config[key]
            if type(value) is not str:_fail('config','NSA variant must be an exact string')
            copied[key]=value
        self.validate_config(copied)
        state=self._checked(source,index,copied)
        if type(keys) is not tuple or len(keys)>len(index.members) or any(type(k) is not str for k in keys) or len(set(keys))!=len(keys) or not callable(open_output):
            _fail('key','NSA batch requires known distinct members in requested order')
        by_key={m.key:m for m in index.members}
        if set(keys)-by_key.keys():_fail('key','NSA batch names an unknown member')
        members=tuple(by_key[k] for k in keys)
        for member in members:self._batch_require(member)
        original=self._body_digest(source,state.size)
        for member in members:
            self._check()
            with open_output(member.key) as output:
                if _aliases(source,output):_fail('stream','NSA batch output aliases the source')
                self._output(output)
                for raw in self._batch_blocks(source,member.state):_write(output,raw)
        if self._body_digest(source,state.size)!=original:
            _fail('conflict','NSA source bytes changed during batch consumers')
        self._checked(source,index,copied)

    def rebuild(self, source, index, replacements, output, config):
        state = self._checked(source, index, config)
        if not isinstance(replacements, Mapping) or _aliases(source, output):
            _fail('stream', 'NSA rebuild needs a separate output and replacement stream mapping')
        changed = {}
        for key, stream in replacements.items():
            member = index.member(key)
            self._require_raw(member)
            if _aliases(stream, source) or _aliases(stream, output):
                _fail('stream', 'NSA replacement streams must be separate')
            length = _size(stream)
            if length > MAX_MEMBER:
                _fail('limit', 'NSA replacement exceeds 256 MiB')
            digest = sha256()
            equal, position = length == member.state.stored, 0
            for block in self._blocks(stream, 0, length):
                digest.update(block)
                if equal and self._read(source, member.state.offset + position, len(block)) != block:
                    equal = False
                position += len(block)
            if not equal:
                changed[key] = (stream, length, digest.digest())
        metadata = bytearray(state.metadata)
        ending = state.size
        for member in index.members:
            if member.key in changed:
                _, length, _ = changed[member.key]
                if ending - state.base > 0xffffffff:
                    _fail('limit', 'NSA relative offset exceeds its 32-bit field')
                if self.sar_layout:
                    struct.pack_into('>II', metadata, member.state.fields_at, ending - state.base, length)
                else:
                    struct.pack_into('>III', metadata, member.state.fields_at, ending - state.base, length, length)
                ending += length
        if ending > MAX_ARCHIVE:
            _fail('limit', 'NSA rebuilt archive exceeds 16 GiB')
        self._output(output)
        _write(output, bytes(metadata))
        for block in self._blocks(source, state.base, state.size - state.base):
            _write(output, block)
        for member in index.members:
            if member.key in changed:
                stream, length, expected = changed[member.key]
                actual = sha256()
                for block in self._blocks(stream, 0, length):
                    actual.update(block)
                    _write(output, block)
                if actual.digest() != expected or _size(stream) != length:
                    _fail('conflict', 'NSA replacement changed during rebuild')
        self._checked(source, index, config)


class SARArchiveCodec(NSAArchiveCodec):
    """Explicit SAR directory. Names and unsupported compressed members stay intact."""
    codec_id = 'vn_ponscripter:sar'
    sar_layout = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': 'plain-sar-raw-v1'}:
            _fail('config', 'Select plain SAR stored records')
