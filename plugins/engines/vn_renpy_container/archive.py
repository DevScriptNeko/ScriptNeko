"""Own standard RPA3 transport; public metadata representation, no runtime loader.

SPDX-License-Identifier: GPL-3.0-only
The original implementation retains its MIT notice in LICENSE. Current cache
contributions and this combined module are distributed under GPL-3.0-only;
see COPYING.md. No external parser implementation is incorporated.
"""
from collections import Counter, OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import re
from threading import RLock
from types import MappingProxyType
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .data_vm import DataVM, encode_index

VARIANT = 'rpa-3.0-single-segment-data-v1'
PY2_VARIANT = 'rpa-3.0-python2-single-segment-v1'
CHUNK = 65536
HEADER_SIZE = 34
MAX_INDEX = 32 * 1024**2
MAX_RATIO = 1000
MAX_MEMBER = 256 * 1024**2
MAX_ARCHIVE = 16 * 1024**3
MAX_FILES = 100000
MAX_CACHE_ENTRIES = 2
MAX_CACHE_BYTES = 32 * 1024**2
HEADER = re.compile(rb'RPA-3\.0 ([0-9a-fA-F]{16}) ([0-9a-fA-F]{8})\n\Z')


def fail(code, message):
    raise GameAssetError(code, message)


def length(stream):
    try:
        saved = stream.tell()
        stream.seek(0, 2)
        count = stream.tell()
        stream.seek(saved)
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError('stream', 'RPA requires seekable binary streams') from error
    if type(count) is not int or count < 0:
        fail('stream', 'RPA stream length is invalid')
    return count


def aliases(first, second):
    if first is second:
        return True
    try:
        return first.fileno() == second.fileno()
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError):
        return False


@dataclass(frozen=True)
class _Entry:
    offset: int
    size: int


@dataclass(frozen=True)
class _Snapshot:
    size: int
    header: bytes
    index_offset: int
    public_key: int
    index_digest: bytes
    expanded_index: int
    protocol: int
    members: tuple


@dataclass(frozen=True)
class _Replacement:
    stream: object
    size: int
    digest: bytes
    changed: bool


class RPA3ArchiveCodec:
    api_version = 1
    codec_id = 'vn_renpy_container:rpa3'
    version = '1.0.1'
    can_write = True
    batch_read_api_version = 1
    sparse_py2_memo = False

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self._metadata_cache = OrderedDict()
        self._metadata_cache_bytes = 0
        self._metadata_cache_lock = RLock()

    def _cached_directory(self, key):
        with self._metadata_cache_lock:
            cached = self._metadata_cache.get(key)
            if cached is not None:
                self._metadata_cache.move_to_end(key)
                return cached[1]
        return None

    def _remember_directory(self, key, index):
        # Retain only builtin immutable primitives, never the caller's index,
        # members, private entry objects or mapping. Every hit reconstructs new
        # public snapshots, so object.__setattr__ cannot poison expected facts.
        state = index.state
        entries = tuple((member.name, member.state.offset, member.size) for member in index.members)
        weight = len(key[-1]) + len(state.header) + 128 + sum(
            len(name.encode('utf-8')) + 256 for name, _, _ in entries)
        if weight > MAX_CACHE_BYTES or MAX_CACHE_ENTRIES < 1:
            return
        value = (state.index_digest, state.expanded_index, state.protocol, entries)
        with self._metadata_cache_lock:
            old = self._metadata_cache.pop(key, None)
            if old is not None:
                self._metadata_cache_bytes -= old[0]
            while self._metadata_cache and (len(self._metadata_cache) >= MAX_CACHE_ENTRIES
                    or self._metadata_cache_bytes + weight > MAX_CACHE_BYTES):
                _, removed = self._metadata_cache.popitem(last=False)
                self._metadata_cache_bytes -= removed[0]
            self._metadata_cache[key] = (weight, value)
            self._metadata_cache_bytes += weight

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'RPA requires the explicit standard single-segment data-only variant')

    def blocks(self, source, offset, count):
        try:
            source.seek(offset)
            while count:
                self.check()
                requested = min(CHUNK, count)
                block = source.read(requested)
                if type(block) is not bytes or not 0 < len(block) <= requested:
                    fail('stream', 'RPA source is truncated or violates bounded binary reads')
                self.check()
                count -= len(block)
                yield block
        except GameAssetError:
            raise
        except (AttributeError, OSError, TypeError, ValueError) as error:
            raise GameAssetError('stream', 'RPA binary input is not readable and seekable') from error

    def read(self, source, offset, count):
        return b''.join(self.blocks(source, offset, count))

    @staticmethod
    def write(output, block):
        try:
            count = output.write(block)
            if type(count) is not int or count != len(block):
                fail('stream', 'RPA output rejected a complete binary block')
        except GameAssetError:
            raise
        except (AttributeError, OSError, TypeError, ValueError) as error:
            raise GameAssetError('stream', 'RPA output is not writable binary data') from error

    def copy(self, source, offset, count, output=None):
        digest = sha256()
        for block in self.blocks(source, offset, count):
            digest.update(block)
            if output is not None:
                self.write(output, block)
        return digest.digest()

    def inflate_index(self, source, offset, stored):
        decoder, output, digest = zlib.decompressobj(), bytearray(), sha256()
        remaining = stored
        ceiling = min(MAX_INDEX, stored * MAX_RATIO)
        try:
            for encoded in self.blocks(source, offset, stored):
                remaining -= len(encoded)
                digest.update(encoded)
                pending = encoded
                while True:
                    self.check()
                    limit = min(CHUNK, ceiling - len(output) + 1)
                    decoded = decoder.decompress(pending, max_length=limit)
                    output += decoded
                    if len(output) > ceiling:
                        fail('compression_limit', 'RPA index expansion exceeds its independent budgets')
                    pending = decoder.unconsumed_tail
                    if decoder.eof:
                        if decoder.unused_data or pending or remaining:
                            fail('compression_trailing', 'RPA index requires one zlib stream without trailing bytes')
                        break
                    if not pending and len(decoded) < limit:
                        break
                    if not pending and not decoded:
                        break
            if not decoder.eof:
                fail('compression', 'RPA index zlib stream is truncated')
        except zlib.error as error:
            raise GameAssetError('compression', 'RPA index framing, dictionary or Adler checksum is invalid') from error
        return bytes(output), digest.digest()

    def _native_metadata(self, source, config, expected=None):
        self.validate_config(config)
        self.check()
        size = length(source)
        if not HEADER_SIZE + 8 <= size <= MAX_ARCHIVE:
            fail('limit', 'RPA native length exceeds its supported budget')
        header = self.read(source, 0, HEADER_SIZE)
        if expected is not None and (size != expected[0] or header != expected[1]):
            fail('conflict', 'RPA source header or length changed after inspection')
        match = HEADER.fullmatch(header)
        if match is None:
            fail('variant', 'Only the exact public RPA-3.0 header is supported')
        index_offset, key = (int(value, 16) for value in match.groups())
        if not HEADER_SIZE <= index_offset <= size - 8 or size - index_offset > MAX_INDEX:
            fail('bounds', 'RPA compressed index lies outside its metadata byte budget')
        # Size, header and every compressed directory byte are read anew on
        # every inspection. Stream identity, timestamp or a hash alone never
        # authorizes reuse, and no member payload is read to find a cache hit.
        encoded = self.read(source, index_offset, size - index_offset)
        cache_key = (size, header, bool(self.sparse_py2_memo), encoded)
        return size, header, index_offset, key, encoded, cache_key

    def inspect(self, source, config):
        size, header, index_offset, key, encoded, cache_key = self._native_metadata(source, config)
        cached = self._cached_directory(cache_key)
        if cached is not None:
            digest, expanded, protocol, entries = cached
            members = []
            for ordinal, (name, offset, count) in enumerate(entries):
                self.check()
                members.append(ArchiveMember(f'member-{ordinal:06d}', name, count, _Entry(offset, count)))
            members = tuple(members)
            state = _Snapshot(size, header, index_offset, key, digest, expanded, protocol, members)
            return ArchiveIndex(self.codec_id, members, state)
        decoded, digest = self.inflate_index(BytesIO(encoded), 0, len(encoded))
        data, protocol = DataVM(decoded, self.cancellation, sparse_py2_memo=self.sparse_py2_memo).run()
        if len(data) > MAX_FILES:
            fail('limit', 'RPA member count exceeds its directory budget')
        members, ranges = [], []
        for ordinal, (name, segments) in enumerate(data.items()):
            self.check()
            if type(segments) is not list or len(segments) != 1:
                fail('variant', 'RPA requires one explicit segment per member')
            record = segments[0]
            if type(record) is not tuple or len(record) not in (2, 3):
                fail('variant', 'RPA segment fields are outside the explicit variant')
            if len(record) == 3 and (type(record[2]) not in (bytes, str) or record[2]):
                fail('variant', 'RPA nonempty or unknown segment prefixes are unsupported')
            if any(type(value) is not int or not 0 <= value <= 0xFFFFFFFFFFFFFFFF for value in record[:2]):
                fail('bounds', 'RPA encoded offset and size must be nonnegative uint64 values')
            offset, count = (value ^ key for value in record[:2])
            if count > MAX_MEMBER or not HEADER_SIZE <= offset <= index_offset or count > index_offset - offset:
                fail('bounds', 'RPA member extent exceeds the opaque data area or size budget')
            entry = _Entry(offset, count)
            members.append(ArchiveMember(f'member-{ordinal:06d}', name, count, entry))
            ranges.append((offset, offset + count))
        previous_end, previous_start = HEADER_SIZE, None
        for start, end in sorted(ranges):
            if start == previous_start or start < previous_end:
                fail('overlap', 'RPA member offsets alias or payload extents overlap')
            previous_start, previous_end = start, end
        members = tuple(members)
        state = _Snapshot(size, header, index_offset, key, digest, len(decoded), protocol, members)
        index = ArchiveIndex(self.codec_id, members, state)
        self._remember_directory(cache_key, index)
        return index

    def metadata_summary(self, source, config):
        index = self.inspect(source, config)
        state = index.state
        extensions = Counter(member.name.rsplit('.', 1)[-1].casefold() if '.' in member.name else '<none>'
                             for member in index.members)
        return {'members': len(index.members), 'archive_bytes': state.size, 'pickle_protocol': state.protocol,
                'compressed_index_bytes': state.size - state.index_offset,
                'expanded_index_bytes': state.expanded_index,
                'member_bytes': sum(member.size for member in index.members),
                'extension_counts': dict(sorted(extensions.items())), 'single_segment': True,
                'nonempty_prefixes': 0, 'payload_read': False}

    def _checked_data(self, source, index, config):
        self.validate_config(config)
        self.check()
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id != self.codec_id
                or type(index.api_version) is not int or index.api_version != 1
                or type(index.members) is not tuple or type(index.state) is not _Snapshot
                or index.members is not index.state.members):
            fail('snapshot', 'RPA requires its original inspected index')
        state = index.state
        if (type(state.size) is not int or not HEADER_SIZE + 8 <= state.size <= MAX_ARCHIVE
                or type(state.header) is not bytes or len(state.header) != HEADER_SIZE
                or type(state.index_offset) is not int or type(state.public_key) is not int
                or type(state.protocol) is not int or type(state.expanded_index) is not int
                or type(state.index_digest) is not bytes):
            fail('snapshot', 'RPA recorded metadata proof has invalid field types')
        try:
            size, header, index_offset, key, _, cache_key = self._native_metadata(
                source, config, expected=(state.size, state.header))
            if size != state.size or header != state.header:
                fail('conflict', 'RPA source header or length changed after inspection')
            data = self._cached_directory(cache_key)
            if data is None:
                canonical = self.inspect(source, config)
                data = (canonical.state.index_digest, canonical.state.expanded_index,
                        canonical.state.protocol, tuple((m.name, m.state.offset, m.size) for m in canonical.members))
        except GameAssetError as error:
            if error.code == 'cancelled':
                raise
            raise GameAssetError('conflict', 'RPA source metadata is no longer valid') from error
        digest, expanded, protocol, entries = data
        if self.sparse_py2_memo and protocol != 2:
            fail('conflict', 'RPA Python2 source protocol is no longer valid')
        if state.index_digest != digest:
            fail('conflict', 'RPA source index changed after inspection')
        lookup = getattr(index, '_members_by_key', None)
        if (len(index.members) != len(entries) or type(lookup) is not MappingProxyType
                or len(lookup) != len(entries)):
            fail('snapshot', 'RPA derived records differ from the canonical source index')
        for ordinal, (member, expected, mapped_key) in enumerate(zip(index.members, entries, lookup)):
            self.check()
            name, offset, count = expected
            expected_key = f'member-{ordinal:06d}'
            if (type(member) is not ArchiveMember or type(member.key) is not str or member.key != expected_key
                    or type(member.name) is not str or member.name != name
                    or type(member.size) is not int or member.size != count
                    or type(member.state) is not _Entry or type(member.state.offset) is not int
                    or type(member.state.size) is not int or member.state.offset != offset or member.state.size != count
                    or type(mapped_key) is not str or mapped_key != expected_key
                    or lookup.get(expected_key) is not member):
                fail('snapshot', 'RPA member or lookup differs from the canonical source index')
        if (state.index_offset != index_offset or state.public_key != key
                or state.expanded_index != expanded or state.protocol != protocol):
            fail('snapshot', 'RPA private metadata differs from the canonical source index')
        return size, header, index_offset, key, digest, expanded, protocol, entries

    def checked(self, source, index, config):
        *proof, entries = self._checked_data(source, index, config)
        members = tuple(ArchiveMember(f'member-{ordinal:06d}', name, count, _Entry(offset, count))
                        for ordinal, (name, offset, count) in enumerate(entries))
        return _Snapshot(*proof, members)

    @staticmethod
    def canonical_member(state, key):
        if (type(key) is not str or len(key) != 13 or not key.startswith('member-')
                or not key[7:].isascii() or not key[7:].isdigit()):
            fail('unknown_member', 'RPA member key is absent')
        ordinal = int(key[7:])
        if ordinal >= len(state.members) or state.members[ordinal].key != key:
            fail('unknown_member', 'RPA member key is absent')
        return state.members[ordinal]

    def bound(self, source, index, config, original):
        current = self._checked_data(source, index, config)
        if (current[0] != original.size or current[1] != original.header
                or current[4] != original.index_digest):
            fail('conflict', 'RPA source metadata changed during this operation')

    def output(self, source, output):
        if aliases(source, output) or length(output) != 0 or output.tell() != 0:
            fail('stream', 'RPA requires a separate empty output at position zero')

    def read_member(self, source, index, member_key, output, config):
        proof = self._checked_data(source, index, config)
        if (type(member_key) is not str or len(member_key) != 13 or not member_key.startswith('member-')
                or not member_key[7:].isascii() or not member_key[7:].isdigit()):
            fail('unknown_member', 'RPA member key is absent')
        ordinal = int(member_key[7:])
        if ordinal >= len(proof[-1]):
            fail('unknown_member', 'RPA member key is absent')
        # Capture private primitive values before tell/seek/write can invoke
        # caller code. No operation uses a caller-owned derived member.
        _, offset, count = proof[-1][ordinal]
        self.output(source, output)
        self.write(output, b'')
        self.copy(source, offset, count, output)
        current = self._checked_data(source, index, config)
        if current[:7] != proof[:7]:
            fail('conflict', 'RPA source metadata changed during this operation')
        self.check()

    def read_members(self, source, index, member_keys, open_output, config):
        """One bounded freshness transaction for a batch of RPA members.

        Capture all native extents before invoking consumer callbacks. Hash the
        requested bodies before, during and after output; check the complete
        native index and caller-owned public graph at transaction closure.
        Consumers must treat all output as provisional until this method ends.
        """
        proof = self._checked_data(source, index, config)
        if (type(member_keys) is not tuple or len(member_keys) > MAX_FILES
                or any(type(key) is not str for key in member_keys)
                or len(set(member_keys)) != len(member_keys) or not callable(open_output)):
            fail('contract', 'RPA batch requires bounded unique member keys and an output factory')
        facts = []
        for key in member_keys:
            if (len(key) != 13 or not key.startswith('member-')
                    or not key[7:].isascii() or not key[7:].isdigit()):
                fail('unknown_member', 'RPA member key is absent')
            ordinal = int(key[7:])
            if ordinal >= len(proof[-1]):
                fail('unknown_member', 'RPA member key is absent')
            _, offset, count = proof[-1][ordinal]
            facts.append((key, offset, count))
        primary = None
        try:
            expected = tuple(self.copy(source, offset, count) for _, offset, count in facts)
            for (key, offset, count), digest in zip(facts, expected, strict=True):
                self.check()
                with open_output(key) as output:
                    self.output(source, output)
                    self.write(output, b'')
                    if self.copy(source, offset, count, output) != digest:
                        fail('conflict', 'RPA member bytes changed during batch output')
            for (_, offset, count), digest in zip(facts, expected, strict=True):
                if self.copy(source, offset, count) != digest:
                    fail('conflict', 'RPA member bytes changed during batch callbacks')
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                current = self._checked_data(source, index, config)
                if current != proof:
                    fail('conflict', 'RPA source metadata changed during batch callbacks')
            except BaseException as error:
                if primary is None:
                    raise
                primary.add_note('RPA batch metadata closure also failed: ' + type(error).__name__)

    def verify(self, plans):
        for plan in plans.values():
            self.check()
            if length(plan.stream) != plan.size or self.copy(plan.stream, 0, plan.size) != plan.digest:
                fail('conflict', 'RPA replacement changed after admission')

    def compress_index(self, raw):
        compressor, output = zlib.compressobj(), bytearray()
        for start in range(0, len(raw), CHUNK):
            self.check()
            output += compressor.compress(raw[start:start + CHUNK])
        self.check()
        output += compressor.flush()
        if len(output) > MAX_INDEX or len(raw) > len(output) * MAX_RATIO:
            fail('compression_limit', 'RPA generated index exceeds its compression budgets')
        return bytes(output)

    def encode_native_index(self, entries, key):
        return encode_index(entries, key, self.cancellation)

    def rebuild(self, source, index, replacements, output, config):
        state = self.checked(source, index, config)
        if not isinstance(replacements, Mapping):
            fail('contract', 'RPA replacement values must be a stream mapping')
        self.output(source, output)
        plans = {}
        for key, stream in replacements.items():
            self.check()
            member = self.canonical_member(state, key)
            if aliases(stream, source) or aliases(stream, output):
                fail('stream', 'RPA replacement streams must be independent')
            count = length(stream)
            if count > MAX_MEMBER:
                fail('limit', 'RPA replacement exceeds its member budget')
            digest = self.copy(stream, 0, count)
            equal = count == member.size and digest == self.copy(source, member.state.offset, member.size)
            plans[key] = _Replacement(stream, count, digest, not equal)
        changed = any(plan.changed for plan in plans.values())
        ending, entries = state.size, []
        for member in state.members:
            self.check()
            plan = plans.get(member.key)
            if plan and plan.changed:
                entries.append((member.name, ending, plan.size))
                ending += max(1, plan.size)
            else:
                entries.append((member.name, member.state.offset, member.size))
        encoded = b''
        if changed:
            raw_index = self.encode_native_index(entries, state.public_key)
            # A different safe representation can consume a different VM
            # budget than the admitted source. Refuse it before output.
            DataVM(raw_index, self.cancellation, sparse_py2_memo=self.sparse_py2_memo).run()
            encoded = self.compress_index(raw_index)
        if ending + len(encoded) > MAX_ARCHIVE:
            fail('limit', 'RPA rebuilt archive exceeds its native length budget')
        self.verify(plans)
        self.bound(source, index, config, state)
        self.write(output, b'')
        if not changed:
            self.copy(source, 0, state.size, output)
        else:
            header = f'RPA-3.0 {ending:016x} {state.public_key:08x}\n'.encode('ascii')
            self.write(output, header)
            self.copy(source, HEADER_SIZE, state.size - HEADER_SIZE, output)
            for member in state.members:
                plan = plans.get(member.key)
                if plan and plan.changed:
                    if self.copy(plan.stream, 0, plan.size, output) != plan.digest:
                        fail('conflict', 'RPA replacement changed while copying')
                    if not plan.size:
                        self.write(output, b'\0')
            for start in range(0, len(encoded), CHUNK):
                self.check()
                self.write(output, encoded[start:start + CHUNK])
        self.verify(plans)
        self.bound(source, index, config, state)
        self.check()


class RPA3Python2ArchiveCodec(RPA3ArchiveCodec):
    """Explicit protocol2 source/writer for the qualified Python2 loader path."""

    codec_id = 'vn_renpy_container:rpa3-py2'
    version = '1.0.0'
    sparse_py2_memo = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': PY2_VARIANT}:
            fail('config', 'RPA Python2 transport requires its explicit protocol2 variant')

    def inspect(self, source, config):
        index = super().inspect(source, config)
        if index.state.protocol != 2:
            fail('variant', 'RPA Python2 transport requires a protocol2 source index')
        return index

    def encode_native_index(self, entries, key):
        return encode_index(entries, key, self.cancellation, protocol=2)
