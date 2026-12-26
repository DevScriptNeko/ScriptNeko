# SPDX-License-Identifier: MIT AND GPL-3.0-only
# Pre-existing component: MIT. Original 2026-10-29 guard contributions: GPL-3.0-only.
"""Independent XP3 codec for standard raw and zlib data without filters.

Format facts were checked against the original engine's XP3Archive.cpp/.h:
https://github.com/krkrz/krkrz/tree/master/base
The upstream root LICENSE was reviewed (BSD-style conditions). No upstream
implementation code or game assets are included here. Owned synthetic fixtures
exercise this Python implementation. Unknown chunks survive a no-op only.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import os
import struct
import sys
from threading import RLock
from types import MappingProxyType
import zlib

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .plain_members import PLAIN_MEMBER_LIMIT, check_plain_member, check_plain_shape, check_plain_size
from . import locale_xp3 as localized
from . import chrono_revision

MAGIC = b"XP3\r\n \n\x1a\x8bg\x01"
VARIANT = "standard-unprotected-v1"
CHAIN_VARIANT = "standard-unprotected-chain-v1"
PLAIN_VARIANT = "standard-flagged-plain-v1"
NUL_VARIANT = "standard-nul-terminated-v1"
NUL_PLAIN_VARIANT = "standard-flagged-plain-nul-v1"
NOTICE_VARIANT = "standard-notice-plain-v1"
NUL_VARIANTS = (NUL_VARIANT, NUL_PLAIN_VARIANT, NOTICE_VARIANT)
MARKED_VARIANTS = (PLAIN_VARIANT, NUL_PLAIN_VARIANT, NOTICE_VARIANT)
SEVEN_REVISIONS = ('seven-days-local-en-v1', 'seven-days-local-ja-v1')
CHAIN_VARIANTS = (CHAIN_VARIANT, PLAIN_VARIANT, *NUL_VARIANTS, *localized.VARIANTS, *SEVEN_REVISIONS)
PROTECTED = 0x80000000
CHUNK = 65536
MAX_INDEX = 32 * 1024**2
MAX_ARCHIVE = 16 * 1024**3
MAX_MEMBER = 256 * 1024**2
MAX_MEMBERS = 100000
MAX_SEGMENTS = 100000
MAX_CACHE_ENTRIES = 4
MAX_CACHE_BYTES = 128 * 1024**2


def _primitive_equal(actual, expected):
    """Cached expected values are immutable builtins, never public records."""
    if actual is expected:
        return True
    if type(actual) is not type(expected):
        return False
    if type(expected) is tuple:
        return len(actual) == len(expected) and all(_primitive_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def _fail(code, message):
    raise GameAssetError(code, message)


def _size(stream):
    try:
        previous = stream.tell()
        stream.seek(0, 2)
        result = stream.tell()
        stream.seek(previous)
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "XP3 requires seekable binary streams") from error
    if type(result) is not int or result < 0:
        _fail("stream", "XP3 stream length is invalid")
    return result


def _write(output, data, position):
    try:
        before = output.tell()
        if type(before) is not int or before != position:
            _fail("stream", "XP3 output position changed between binary blocks")
        count = output.write(data)
        after = output.tell()
        if type(count) is not int or count != len(data):
            _fail("stream", "XP3 output rejected a complete binary block")
        if type(after) is not int or after != position + len(data):
            _fail("stream", "XP3 output did not advance by its complete binary block")
        return after
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "XP3 requires a writable binary output") from error


def _aliases(first, second):
    """Reject two wrappers/handles addressing the same ordinary file."""
    if first is second:
        return True
    try:
        first_fd, second_fd = first.fileno(), second.fileno()
        left, right = os.fstat(first_fd), os.fstat(second_fd)
        return first_fd == second_fd or bool(left.st_ino and
            (left.st_dev, left.st_ino) == (right.st_dev, right.st_ino))
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError):
        return False


def _empty_output(source, output):
    if _aliases(source, output) or _size(output) != 0:
        _fail("stream", "XP3 requires a separate empty output at position zero")
    try:
        position = output.tell()
    except GameAssetError:
        raise
    except (AttributeError, OSError, TypeError, ValueError) as error:
        raise GameAssetError("stream", "XP3 requires a separate seekable output") from error
    if type(position) is not int or position != 0:
        _fail("stream", "XP3 requires a separate empty output at position zero")


def _chunk(tag, data):
    return tag + struct.pack("<Q", len(data)) + data


@dataclass(frozen=True)
class _Segment:
    method: int
    offset: int
    original: int
    stored: int


@dataclass(frozen=True)
class _Record:
    name: str
    flags: int
    original: int
    stored: int
    checksum: int
    segments: tuple
    chunks: tuple
    raw: bytes
    unknown: bool


@dataclass(frozen=True)
class _Snapshot:
    size: int
    index_offset: int
    index_end: int
    method: int
    signature: bytes
    top_chunks: tuple
    records: tuple
    members: tuple
    unknown: bool
    blocks: tuple
    variant: str
    unsafe_names: tuple


@dataclass(frozen=True)
class _IndexBlock:
    offset: int
    end: int
    flag: int
    chunks: tuple


class XP3ArchiveCodec:
    api_version = 1
    batch_read_api_version = 1
    codec_id = "vn_kirikiri:xp3"
    version = "1.0.0"
    can_write = True

    def __init__(self, cancellation=None):
        # ArchiveCodec has no per-call cancellation argument. A host may supply
        # its public SDK Cancellation object when constructing an invocation.
        self.cancellation = cancellation
        self._proof_cache = ()
        self._proof_cache_bytes = 0
        self._proof_cache_lock = RLock()
        self._marco_proofs = frozenset()

    def _verify_marco_revision(self, original, edited, language):
        # A fresh decoded checksum and both strong digests are mandatory even
        # on a hit. Retain at most 99 immutable pairs, no script bodies.
        from . import marco_revision
        self._check()
        pair = (language, sha256(original).digest(), sha256(edited).digest())
        with self._proof_cache_lock:
            if pair in self._marco_proofs:
                return
        marco_revision.verify(original, edited, language)
        self._check()
        with self._proof_cache_lock:
            if len(self._marco_proofs) >= 99:
                self._marco_proofs = frozenset()
            self._marco_proofs = self._marco_proofs.union((pair,))

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    def _retained_bytes(self, value):
        """Count the entire cache storage tuple, keys and primitive facts."""
        pending, seen, total = [value], set(), 0
        while pending:
            self._check()
            item = pending.pop()
            if id(item) in seen:
                continue
            seen.add(id(item))
            if type(item) not in (tuple, bytes, str, int, bool, type(None)):
                _fail("index", "XP3 cache authority must contain immutable primitive facts only")
            total += sys.getsizeof(item)
            if total > MAX_CACHE_BYTES:
                return total
            if type(item) is tuple:
                pending.extend(item)
        return total

    def _cached_proof(self, key):
        self._check()
        with self._proof_cache_lock:
            while self._proof_cache and (len(self._proof_cache) > MAX_CACHE_ENTRIES
                                          or self._proof_cache_bytes > MAX_CACHE_BYTES):
                self._proof_cache = self._proof_cache[1:]
                self._proof_cache_bytes = self._retained_bytes(self._proof_cache) if self._proof_cache else 0
            for number, (stored_key, proof) in enumerate(self._proof_cache):
                if stored_key == key:
                    self._proof_cache = (self._proof_cache[:number] + self._proof_cache[number + 1:]
                                         + (self._proof_cache[number],))
                    return proof
        return None

    def _remember_proof(self, key, proof):
        entry = (key, proof)
        # A cache miss never changes format admission. Over-budget entries are
        # not retained; the next call repeats ordinary complete validation.
        if MAX_CACHE_ENTRIES < 1 or self._retained_bytes((entry,)) > MAX_CACHE_BYTES:
            return
        with self._proof_cache_lock:
            proposed = tuple(e for e in self._proof_cache if e[0] != key) + (entry,)
            while proposed:
                weight = self._retained_bytes(proposed)
                if len(proposed) <= MAX_CACHE_ENTRIES and weight <= MAX_CACHE_BYTES:
                    self._proof_cache, self._proof_cache_bytes = proposed, weight
                    return
                proposed = proposed[1:]

    @staticmethod
    def _freeze_state(state):
        records = tuple((r.name, r.flags, r.original, r.stored, r.checksum,
                         tuple((s.method, s.offset, s.original, s.stored) for s in r.segments),
                         r.chunks, r.raw, r.unknown) for r in state.records)
        blocks = tuple((b.offset, b.end, b.flag, b.chunks) for b in state.blocks)
        return (state.size, state.index_offset, state.index_end, state.method, state.signature,
                state.top_chunks, records, state.unknown, blocks, state.variant, state.unsafe_names)

    @staticmethod
    def _record_from_facts(facts):
        name, flags, original, stored, checksum, segments, chunks, raw, unknown = facts
        return _Record(name, flags, original, stored, checksum,
                       tuple(_Segment(*segment) for segment in segments), chunks, raw, unknown)

    def _index_from_facts(self, proof):
        size, offset, end, method, signature, top, facts, unknown, blocks, variant, unsafe = proof
        records, members = [], []
        for ordinal, row in enumerate(facts):
            self._check()
            record = self._record_from_facts(row)
            records.append(record)
            if self._visible(record.name, variant):
                members.append(ArchiveMember(f"member-{ordinal:06d}", record.name, record.original, record))
        member_tuple = tuple(members)
        state = _Snapshot(size, offset, end, method, signature, top, tuple(records), member_tuple,
                          unknown, tuple(_IndexBlock(*block) for block in blocks), variant, unsafe)
        return ArchiveIndex(self.codec_id, member_tuple, state)

    def _proof(self, source, variant):
        native = self._native_metadata(source, variant=variant)
        proof = self._cached_proof(native[-1])
        if proof is None:
            state = self._parse(source, variant=variant, native=native)
            # Enforce all public SDK member/name/collision limits before caching.
            ArchiveIndex(self.codec_id, state.members, state)
            proof = self._freeze_state(state)
            self._remember_proof(native[-1], proof)
        return proof

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {"variant"}
                or type(config["variant"]) is not str or config["variant"] not in (VARIANT, *CHAIN_VARIANTS, *chrono_revision.VARIANTS)):
            _fail("config", "XP3 requires an explicit supported standard variant")

    def _configuration(self, config):
        if not isinstance(config, Mapping):
            _fail('config', 'XP3 configuration must be a mapping')
        captured = {}
        for key in config:
            if type(key) is not str or key != 'variant' or captured:
                _fail('config', 'XP3 configuration requires one unique known key')
            value = config[key]
            if type(value) is not str or len(value) > 64:
                _fail('config', 'XP3 variant must be a bounded exact string')
            captured[key] = value
        self.validate_config(captured)
        return captured

    def _blocks(self, source, offset, length):
        try:
            while length:
                self._check()
                requested = min(CHUNK, length)
                # A caller's output/cancellation callback can reposition the
                # source between yields. Each bounded read owns its offset.
                source.seek(offset)
                raw = source.read(requested)
                if type(raw) is not bytes or not 0 < len(raw) <= requested:
                    _fail("truncated", "XP3 data is truncated or violates bounded binary reads")
                length -= len(raw)
                offset += len(raw)
                yield raw
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError("stream", "XP3 binary source cannot be read") from error

    def _read(self, source, offset, length):
        return b"".join(self._blocks(source, offset, length))

    def _inflate(self, blocks, expected):
        decoder = zlib.decompressobj()
        produced = 0
        try:
            for block in blocks:
                if decoder.eof:
                    _fail("compression", "XP3 compressed stream has trailing bytes")
                pending = block
                while pending:
                    self._check()
                    raw = decoder.decompress(pending, min(CHUNK, expected - produced + 1))
                    pending = decoder.unconsumed_tail
                    produced += len(raw)
                    if produced > expected:
                        _fail("limit", "XP3 expansion exceeds its declared size")
                    if raw:
                        yield raw
                    if decoder.unused_data:
                        _fail("compression", "XP3 compressed stream has trailing bytes")
            if not decoder.eof or produced != expected:
                _fail("compression", "XP3 compressed stream has an invalid ending or size")
        except zlib.error as error:
            raise GameAssetError("compression", "XP3 zlib data is invalid") from error

    def _chunks(self, data):
        position = 0
        while position < len(data):
            self._check()
            if len(data) - position < 12:
                _fail("index", "XP3 chunk header is truncated")
            tag = data[position:position + 4]
            length, = struct.unpack_from("<Q", data, position + 4)
            end = position + 12 + length
            if end > len(data):
                _fail("index", "XP3 chunk extends outside its index")
            yield tag, data[position + 12:end], data[position:end]
            position = end

    def _native_metadata(self, source, *, variant):
        """Fresh literal header and every bounded encoded index-chain span."""
        self._check()
        size = _size(source)
        if not 19 <= size <= MAX_ARCHIVE:
            _fail("limit", "XP3 archive length is outside the supported bounds")
        header = self._read(source, 0, 19)
        if header[:11] != MAGIC:
            _fail("variant", "Only standalone standard XP3 headers are supported")
        index_offset, = struct.unpack_from("<Q", header, 11)
        next_offset = index_offset
        native_blocks, visited = [], set()
        stored_total = expanded_total = 0
        metadata_digest = sha256(header)
        while True:
            self._check()
            if len(native_blocks) >= 128:
                _fail("limit", "XP3 index chain exceeds 128 blocks")
            if next_offset in visited:
                _fail("index", "XP3 index chain contains a cycle")
            if not 19 <= next_offset <= size - 9:
                _fail("index", "XP3 index offset is outside the archive")
            visited.add(next_offset)
            flag = self._read(source, next_offset, 1)[0]
            if flag not in (0, 1, 0x80, 0x81):
                _fail("variant", "Unknown XP3 index flags or encoding")
            if flag & 0x80 and variant not in CHAIN_VARIANTS:
                _fail("variant", "Chained XP3 indexes require the explicit chain variant")
            method = flag & 1
            prefix = 17 if method else 9
            if next_offset + prefix > size:
                _fail("index", "XP3 index header is truncated")
            fields = self._read(source, next_offset + 1, prefix - 1)
            stored, = struct.unpack_from("<Q", fields)
            expanded = struct.unpack_from("<Q", fields, 8)[0] if method else stored
            stored_total += stored
            expanded_total += expanded
            if stored_total > MAX_INDEX or expanded_total > MAX_INDEX:
                _fail("limit", "XP3 index chain exceeds the combined 32 MiB budget")
            data_end = next_offset + prefix + stored
            block_end = data_end + (8 if flag & 0x80 else 0)
            if block_end > size:
                _fail("index", "XP3 index block extends outside the archive")
            if any(next_offset < block[1] and block[0] < block_end for block in native_blocks):
                _fail("index", "XP3 index blocks overlap")
            encoded = self._read(source, next_offset, block_end - next_offset)
            if encoded[:prefix] != bytes([flag]) + fields:
                _fail("conflict", "XP3 index framing changed during its bounded read")
            metadata_digest.update(encoded)
            native_blocks.append((next_offset, block_end, flag, stored, expanded, prefix, encoded))
            if not flag & 0x80:
                break
            next_offset, = struct.unpack("<Q", encoded[-8:])
        if variant == NOTICE_VARIANT:
            # The literal lives outside the index. Check it even on a cache hit.
            if (size < 950 or any(start < 950 and end > 40 for start, end, *_ in native_blocks)
                    or sha256(self._read(source, 40, 910)).hexdigest() != localized.MARKER):
                _fail('index', 'Unrecognized XP3 author metadata')
        key = (variant, size, header, tuple((block[0], block[-1]) for block in native_blocks))
        return size, index_offset, metadata_digest.digest(), tuple(native_blocks), key

    @staticmethod
    def _projects_member(name):
        return True

    def _visible(self, name, variant):
        slot = localized.VARIANTS.get(variant)
        return localized.projected(name, slot) if slot else self._projects_member(name)

    @staticmethod
    def _allows_large_opaque_member(name, raw):
        return False

    def _parse(self, source, *, metadata_only=False, variant=VARIANT, native=None):
        native = self._native_metadata(source, variant=variant) if native is None else native
        size, index_offset, signature, native_blocks, _ = native
        slot = localized.VARIANTS.get(variant)
        timed_slot = slot is not None and slot.title in ('marco', 'nora')
        raw_blocks = []
        for start, end, flag, stored, expanded, prefix, encoded in native_blocks:
            self._check()
            blocks = (encoded[position:min(position + CHUNK, prefix + stored)]
                      for position in range(prefix, prefix + stored, CHUNK))
            data = b"".join(self._inflate(blocks, expanded)) if flag & 1 else encoded[prefix:prefix + stored]
            raw_blocks.append((start, end, flag, data))
        records, top_chunks, members = [], [], []
        unsafe_names = []
        unknown, segment_total, timed_count = False, 0, 0
        per_block_chunks = [[] for _ in raw_blocks]
        all_chunks = ((block_number, chunk) for block_number, (_, _, _, data) in enumerate(raw_blocks)
                      for chunk in self._chunks(data))
        for block_number, (tag, payload, raw) in all_chunks:
            if variant == NOTICE_VARIANT:
                # Retain this exact record in its native block. It has no SDK
                # ordinal, path, data stream or replacement key.
                if not top_chunks:
                    if tag != b'File' or sha256(raw).hexdigest() not in localized.AUTHOR_NOTICES:
                        _fail('index', 'Expected the fixed XP3 author record')
                    top_chunks.append((tag, raw, None))
                    per_block_chunks[block_number].append((tag, raw, None))
                    continue
                if tag != b'File':
                    _fail('variant', 'Unknown XP3 directory extensions cannot be rewritten')
            if tag != b"File":
                unknown = True
                top_chunks.append((tag, raw, None))
                per_block_chunks[block_number].append((tag, raw, None))
                continue
            if len(records) >= MAX_MEMBERS:
                _fail("limit", "XP3 has too many members")
            chunks = tuple(self._chunks(payload))
            known = {}
            record_unknown = False
            for child_tag, child_data, _ in chunks:
                if child_tag in (b"info", b"segm", b"adlr"):
                    if child_tag in known:
                        _fail("index", "XP3 member contains duplicate required chunks")
                    known[child_tag] = child_data
                else:
                    record_unknown = True
            if set(known) != {b"info", b"segm", b"adlr"}:
                _fail("index", "XP3 member is missing required metadata")
            info, segm, adlr = known[b"info"], known[b"segm"], known[b"adlr"]
            if len(info) < 22 or len(adlr) != 4 or len(segm) % 28:
                _fail("index", "XP3 member metadata has an invalid length")
            flags, original, archived, name_units = struct.unpack_from("<IQQH", info)
            if flags and not metadata_only and not ((variant in MARKED_VARIANTS or slot) and flags == PROTECTED):
                _fail("protected" if flags & PROTECTED else "variant", "Protected or custom-filter XP3 members are unsupported")
            name_end = 22 + name_units * 2
            # Never strip data within the declared name. Inventory may observe
            # mixed framing. Each editable configuration requires a single form.
            terminated = len(info) == name_end + 2 and info[name_end:] == b"\0\0"
            # A plain producer stores an eight-byte creation time. Preserve
            # it as metadata, never as an offset or a filesystem instruction.
            # A fixed-width time is independent of name termination. Only
            # accept the exact producer order in a uniform plain directory.
            if (record_unknown
                    and ((not flags and (metadata_only or (terminated and variant in (NUL_VARIANT, NOTICE_VARIANT))
                                         or (not terminated and variant in (VARIANT, CHAIN_VARIANT))))
                         or (terminated and (timed_slot or variant == NOTICE_VARIANT) and flags == PROTECTED))
                    and len(chunks) == 4 and len(chunks[0][1]) == 8
                    and tuple(c[0] for c in chunks) == (b"time", b"adlr", b"segm", b"info")):
                record_unknown = False
                timed_count += 1
            if not metadata_only and (variant in NUL_VARIANTS or timed_slot):
                if not terminated:
                    _fail("variant", "XP3 requires exactly one NUL after each declared name")
            elif len(info) != name_end and not (metadata_only and terminated):
                _fail("variant", "XP3 info has an unknown name or extension layout")
            try:
                name = info[22:name_end].decode("utf-16-le", errors="strict")
            except UnicodeError as error:
                raise GameAssetError("name", "XP3 member name is not valid UTF-16LE") from error
            projects_member = self._visible(name, variant)
            if variant == NOTICE_VARIANT:
                order = tuple(c[0] for c in chunks)
                if (order not in ((b'adlr', b'segm', b'info'), (b'time', b'adlr', b'segm', b'info'))
                        or len(segm) != 28 or not original or not archived):
                    _fail('variant', 'Unexpected file layout after XP3 notice')
            if original > MAX_MEMBER and (projects_member or not (
                    localized.opaque_movie(variant, name, raw) or self._allows_large_opaque_member(name, raw))):
                _fail("limit", "XP3 member exceeds the 256 MiB budget")
            segments = []
            for method, offset, segment_original, segment_stored in struct.iter_unpack("<IQQQ", segm):
                segment_total += 1
                if segment_total > MAX_SEGMENTS:
                    _fail("limit", "XP3 has too many segments")
                if method not in (0, 1):
                    _fail("variant", "Unknown XP3 segment flags or encoding")
                if (offset < (950 if variant == NOTICE_VARIANT else 19)
                        or offset > size or segment_stored > size - offset
                        or any(offset < end and start < offset + segment_stored for start, end, _, _ in raw_blocks)):
                    _fail("bounds", "XP3 segment overlaps metadata or lies outside its archive")
                if method == 0 and segment_original != segment_stored:
                    _fail("index", "Raw XP3 segment sizes disagree")
                segments.append(_Segment(method, offset, segment_original, segment_stored))
            if sum(s.original for s in segments) != original or sum(s.stored for s in segments) != archived:
                # The original writer's informational record points into a
                # fixed 910-byte literal. Do not treat it as a member or relax
                # size checks on other entries, even for this exact edition.
                if not (not records and not projects_member and timed_slot
                        and sha256(raw).hexdigest() == localized.LONG_NOTICE
                        and size >= 950 and sha256(self._read(source, 40, 910)).hexdigest() == localized.MARKER):
                    raise GameAssetError("index", "XP3 segment totals disagree with member metadata",
                                         "xp3_segment_totals")
            checksum, = struct.unpack("<I", adlr)
            record = _Record(name, flags, original, archived, checksum, tuple(segments), chunks, raw, record_unknown)
            ordinal = len(records)
            records.append(record)
            try:
                # Validate every native path. The temporary zero-sized check
                # is discarded for records outside the public projection.
                member = ArchiveMember(f"member-{ordinal:06d}", name, original if projects_member else 0, record)
                if projects_member:
                    members.append(member)
            except GameAssetError as error:
                if error.code != "member_name":
                    raise
                if (slot and ordinal == 0 and not projects_member
                        and sha256(raw).hexdigest() == localized.notice_digest(slot)):
                    # Preserve the fixed notice as opaque native metadata.
                    # It is never a virtual path, extraction target or edit key.
                    top_chunks.append((tag, raw, ordinal))
                    per_block_chunks[block_number].append((tag, raw, ordinal))
                    continue
                # Inventory only: report structural categories without member
                # names. Such an index cannot be used to read or rebuild.
                parts = name.split("/")
                reasons = []
                if name.startswith("./"):
                    reasons.append("leading_current_directory")
                if any(part == ".." for part in parts):
                    reasons.append("parent_component")
                if any(not part for part in parts):
                    reasons.append("empty_component")
                if "\\" in name:
                    reasons.append("backslash")
                if any(part.endswith((" ", ".")) for part in parts):
                    reasons.append("trailing_dot_or_space")
                unsafe_names.extend(reasons or ["other_sdk_name_policy"])
            top_chunks.append((tag, raw, ordinal))
            per_block_chunks[block_number].append((tag, raw, ordinal))
            unknown = unknown or record_unknown
        if unsafe_names and not metadata_only:
            _fail("member_name", "XP3 member names violate the portable SDK path policy")
        if slot:
            localized.validate_directory(records, slot, unknown)
        if timed_count and timed_count != len(records) and not timed_slot:
            unknown = True
        if variant in NUL_VARIANTS and (not records or unknown):
            _fail("variant", "Terminated XP3 requires a complete known directory")
        member_tuple = tuple(members)
        # Metadata-only binding intentionally avoids reading payload at inspect.
        index_blocks = tuple(_IndexBlock(start, end, flag, tuple(chunks))
                             for (start, end, flag, _), chunks in zip(raw_blocks, per_block_chunks))
        return _Snapshot(size, index_offset, raw_blocks[-1][1], raw_blocks[-1][2] & 1,
                         signature, tuple(top_chunks), tuple(records), member_tuple,
                         unknown, index_blocks, variant, tuple(unsafe_names))

    def inspect(self, source, config):
        config = self._configuration(config)
        index = self._index_from_facts(self._proof(source, config["variant"]))
        if slot := localized.VARIANTS.get(config['variant']):
            localized.verify_stock(self, source, index, slot)
        if config['variant'] in SEVEN_REVISIONS:
            from . import seven_days_revision
            seven_days_revision.verify(self, source, index)
        if config["variant"] in chrono_revision.VARIANTS:
            chrono_revision.verify(self, source, index)
        if config["variant"] in MARKED_VARIANTS:
            # Cached metadata never attests to the contents of the current file.
            self._verify_plain(source, index, {})
        return index

    @staticmethod
    def locale_inventory():
        return tuple(localized.SLOTS)

    @staticmethod
    def excluded_locale_keys(config):
        return localized.shared_keys(config['variant'])

    def locale_context(self, stream, index, config, locale=None):
        proof = self._checked(stream, index, config)
        slot = localized.VARIANTS[proof[9]]
        return localized.language_config(self, stream, self._index_from_facts(proof).state, slot, locale)

    @staticmethod
    def locale_script(name, raw, settings):
        provider = localized.hashihime if settings['variant'] == localized.hashihime.VARIANT else localized.morgana
        if provider is localized.morgana and name == provider.morgana_names.PATH:
            if settings.get('dialect') not in provider._BOOKMARK_DIALECTS:
                return False
            try:
                provider.parse(raw, dict(settings, dialect=provider.morgana_names.DIALECT))
            except FormatError:
                return False
            return True
        return provider.candidate(name, raw)

    def _verify_plain(self, source, index, replacements):
        notice = index.state.variant == NOTICE_VARIANT
        try:
            check_plain_shape(index, {key: value[1] for key, value in replacements.items()},
                              all_entries=notice)
        except GameAssetError as fault:
            # On an otherwise unsupported directory, report a more specific
            # checksum error if a bounded native KAG read establishes one.
            if (notice and not replacements and len(index.members) <= PLAIN_MEMBER_LIMIT
                    and fault.code in ('protected', 'limit')):
                self._check_notice_scripts(source, index)
            raise
        pixels = 0
        for member in index.members:
            self._check()
            record = member.state
            if not record.flags and not notice:
                # Ordinary members keep their native representation.
                for _ in self._decoded_blocks(source, record):
                    pass
                continue
            raw = b"".join(self._decoded_blocks(source, record))
            area = check_plain_member(record.name, raw)
            if member.key in replacements:
                stream, length, _, expected = replacements[member.key]
                raw = self._read(stream, 0, length)
                if sha256(raw).digest() != expected:
                    _fail("conflict", "XP3 replacement changed during format validation")
                area = max(area, check_plain_member(record.name, raw))
            pixels += area
            if pixels > 32 * 1024**2:
                _fail("limit", "Marked XP3 images exceed the aggregate pixel budget")

    def _check_notice_scripts(self, source, index):
        remaining = 128 * 1024**2
        for member in index.members:
            self._check()
            if not member.name.casefold().endswith('.ks'):
                continue
            check_plain_size(member.name, member.size)
            remaining -= max(member.size, member.state.stored)
            if remaining < 0:
                _fail('limit', 'XP3 scenario validation exceeds the byte budget')
            for _ in self._decoded_blocks(source, member.state):
                pass

    def author_directory(self, source):
        """Census only. Never return member paths, offsets or custom payloads."""
        size, _, _, blocks, _ = self._native_metadata(source, variant=CHAIN_VARIANT)
        if (size < 950 or sha256(self._read(source, 40, 910)).hexdigest() != localized.MARKER
                or any(start < 950 and end > 40 for start, end, *_ in blocks)):
            return None
        family = None
        files = timed = tags = 0
        notice = False
        empty_offset = None
        for _, _, flag, stored, expanded, prefix, encoded in blocks:
            self._check()
            payload = encoded[prefix:prefix + stored]
            if flag & 1:
                pieces = (payload[i:i + CHUNK] for i in range(0, stored, CHUNK))
                payload = b''.join(self._inflate(pieces, expanded))
            for tag, body, raw in self._chunks(payload):
                if tag != b'File':
                    if family is not None and tag != family:
                        return None
                    family = tag
                    tags += 1
                    if tags > MAX_MEMBERS or not localized.index_field(tag, len(body)):
                        return None
                    continue
                if not notice:
                    if sha256(raw).hexdigest() not in localized.AUTHOR_NOTICES:
                        return None
                    notice = True
                    continue
                files += 1
                if files >= MAX_MEMBERS or len(body) > 132000:
                    return None
                fields = tuple(self._chunks(body))
                if len(fields) == 4 and fields[0][0] == b'time' and len(fields[0][1]) == 8:
                    timed += 1
                    fields = fields[1:]
                if tuple(c[0] for c in fields) != (b'adlr', b'segm', b'info'):
                    return None
                adlr, segm, info = (c[1] for c in fields)
                if len(adlr) != 4 or len(segm) != 28 or len(info) < 24:
                    return None
                flags, original, stored_size, n = struct.unpack_from('<IQQH', info)
                method, offset, length, packed = struct.unpack('<IQQQ', segm)
                if (flags not in (0, PROTECTED) or not n or len(info) != 24 + n * 2 or info[-2:] != b'\0\0'
                        or method not in (0, 1) or not packed
                        or (original, stored_size) != (length, packed) or not method and length != packed
                        or offset < 950 or offset + packed > size
                        or any(offset < end and start < offset + packed for start, end, *_ in blocks)):
                    return None
                if not length:
                    # Permit one exact empty zlib envelope for census only.
                    if (empty_offset is not None or (method, packed) != (1, 8)
                            or adlr != struct.pack('<I', zlib.adler32(b''))):
                        return None
                    empty_offset = offset
        if (not files or (family in (b'Hxv4', b'sen:') and tags != 1)
                or (family in (b'hnfn', b'eliF', b'yuzu') and abs(tags - files) > 1)):
            return None
        if empty_offset is not None:
            if family != b'Hxv4' or files < 2:
                return None
            envelope = self._read(source, empty_offset, 8)
            try:
                if tuple(self._inflate((envelope,), 0)):
                    return None
            except GameAssetError as error:
                if error.code not in ('compression', 'limit'):
                    raise
                return None
        return dict(family=(family or b'File').decode('ascii'), members=files, timed=timed, fields=tags)

    def metadata_summary(self, source):
        """Read only index metadata, including protection flags; never payloads.

        This is an inventory diagnostic, not permission to read a protected
        member. Inventory counts terminated names even in mixed directories.
        Names and content are absent from the returned value.
        """
        state = self._parse(source, metadata_only=True, variant=CHAIN_VARIANT)
        flags = {}
        unsafe_reasons = {}
        for record in state.records:
            key = f"0x{record.flags:08x}"
            flags[key] = flags.get(key, 0) + 1
        for reason in state.unsafe_names:
            unsafe_reasons[reason] = unsafe_reasons.get(reason, 0) + 1
        terminal_nul_names = sum(
            len(data) == 24 + struct.unpack_from("<H", data, 20)[0] * 2
            for record in state.records for tag, data, _ in record.chunks if tag == b"info")
        return {"member_count": len(state.records), "segment_count": sum(len(r.segments) for r in state.records),
                "info_flags": flags, "index_encoding": ["zlib" if b.flag & 1 else "raw" for b in state.blocks],
                "terminal_nul_name_members": terminal_nul_names,
                "index_block_count": len(state.blocks), "unknown_chunks": state.unknown,
                "unsafe_name_reasons": unsafe_reasons,
                "protected_members": sum(bool(r.flags & 0x80000000) for r in state.records),
                "expanded_member_bytes": sum(r.original for r in state.records), "payload_read": False}

    @staticmethod
    def _record_matches(record, facts):
        if type(record) is not _Record:
            return False
        for name, expected in zip(('name', 'flags', 'original', 'stored', 'checksum'), facts[:5]):
            if not _primitive_equal(getattr(record, name, None), expected):
                return False
        segments = getattr(record, 'segments', None)
        if type(segments) is not tuple or len(segments) != len(facts[5]):
            return False
        for segment, expected in zip(segments, facts[5]):
            if (type(segment) is not _Segment or type(segment.method) is not int
                    or type(segment.offset) is not int or type(segment.original) is not int
                    or type(segment.stored) is not int
                    or (segment.method, segment.offset, segment.original, segment.stored) != expected):
                return False
        return (_primitive_equal(getattr(record, 'chunks', None), facts[6])
                and _primitive_equal(getattr(record, 'raw', None), facts[7])
                and _primitive_equal(getattr(record, 'unknown', None), facts[8]))

    def _validate_index(self, index, proof):
        state = index.state
        for name, expected in zip(('size', 'index_offset', 'index_end', 'method', 'signature',
                                   'top_chunks'), proof[:6]):
            if not _primitive_equal(getattr(state, name, None), expected):
                _fail('index', 'XP3 snapshot differs from freshly verified primitive metadata')
        if (not _primitive_equal(getattr(state, 'unknown', None), proof[7])
                or not _primitive_equal(getattr(state, 'variant', None), proof[9])
                or not _primitive_equal(getattr(state, 'unsafe_names', None), proof[10])):
            _fail('index', 'XP3 snapshot fields differ from canonical metadata')
        records, blocks, lookup = getattr(state, 'records', None), getattr(state, 'blocks', None), getattr(index, '_members_by_key', None)
        projected = tuple(n for n, facts in enumerate(proof[6]) if self._visible(facts[0], proof[9]))
        if (type(records) is not tuple or len(records) != len(proof[6]) or len(records) > MAX_MEMBERS
                or type(index.members) is not tuple or len(index.members) != len(projected)
                or type(blocks) is not tuple or len(blocks) != len(proof[8])
                or type(lookup) is not MappingProxyType or len(lookup) != len(projected)):
            _fail('index', 'XP3 derived directory/lookup shape changed')
        expanded_total, segment_total = 0, 0
        for record, facts in zip(records, proof[6]):
            self._check()
            expanded_total += facts[2]
            segment_total += len(facts[5])
            if ((facts[2] > MAX_MEMBER and not self._allows_large_opaque_member(facts[0], facts[7])
                 and not localized.opaque_movie(proof[9], facts[0], facts[7]))
                    or expanded_total > MAX_ARCHIVE or segment_total > MAX_SEGMENTS):
                _fail('limit', 'XP3 canonical directory exceeds native member/segment budgets')
            if not self._record_matches(record, facts):
                _fail('index', 'XP3 member differs from canonical primitive facts')
        for ordinal, member, mapped_key in zip(projected, index.members, lookup):
            record, facts = records[ordinal], proof[6][ordinal]
            key = f'member-{ordinal:06d}'
            if (type(member) is not ArchiveMember
                    or type(member.key) is not str or member.key != key
                    or type(member.name) is not str or member.name != facts[0]
                    or type(member.size) is not int or member.size != facts[2]
                    or member.state is not record or type(mapped_key) is not str or mapped_key != key
                    or lookup.get(key) is not member):
                _fail('index', 'XP3 member or derived lookup differs from canonical primitive facts')
        for block, expected in zip(blocks, proof[8]):
            self._check()
            if (type(block) is not _IndexBlock
                    or not _primitive_equal(getattr(block, 'offset', None), expected[0])
                    or not _primitive_equal(getattr(block, 'end', None), expected[1])
                    or not _primitive_equal(getattr(block, 'flag', None), expected[2])
                    or not _primitive_equal(getattr(block, 'chunks', None), expected[3])):
                _fail('index', 'XP3 index-block fields differ from canonical primitive facts')

    def _checked(self, source, index, config):
        config = self._configuration(config)
        if (type(index) is not ArchiveIndex or type(index.codec_id) is not str or index.codec_id != self.codec_id
                or type(index.api_version) is not int or index.api_version != 1
                or type(index.state) is not _Snapshot or index.members is not index.state.members):
            _fail("index", "XP3 requires its original inspected archive index")
        state = index.state
        if _size(source) != state.size or config["variant"] != state.variant:
            _fail("conflict", "XP3 source length changed after inspection")
        try:
            proof = self._proof(source, config['variant'])
        except GameAssetError as error:
            if error.code == 'cancelled':
                raise
            raise GameAssetError('conflict', 'XP3 source metadata is no longer valid') from error
        if proof[4] != state.signature:
            _fail("conflict", "XP3 source metadata changed after inspection")
        self._validate_index(index, proof)
        self._check()
        return proof

    def _selected_record(self, proof, key):
        if (type(key) is not str or len(key) != 13 or not key.startswith('member-')
                or not key[7:].isascii() or not key[7:].isdecimal()):
            _fail('unknown_member', 'XP3 requires a canonical bounded member key')
        ordinal = int(key[7:])
        if ordinal >= len(proof[6]) or not self._visible(proof[6][ordinal][0], proof[9]):
            _fail('unknown_member', 'XP3 member key is absent from the canonical directory')
        return self._record_from_facts(proof[6][ordinal])

    def _member_blocks(self, source, record, variant=None):
        if variant in localized.VARIANTS:
            # Only exact pinned plaintext archives qualify. Buffer and
            # verify the entire member before handing it to the caller.
            raw = b"".join(self._decoded_blocks(source, record))
            for start in range(0, len(raw), CHUNK):
                self._check()
                yield raw[start:start + CHUNK]
            return
        if record.flags or variant == NOTICE_VARIANT:
            # Do not expose even a prefix until the complete current body
            # passes the native checksum and its own format reader.
            check_plain_size(record.name, record.original)
            raw = b"".join(self._decoded_blocks(source, record))
            check_plain_member(record.name, raw)
            for start in range(0, len(raw), CHUNK):
                self._check()
                yield raw[start:start + CHUNK]
            return
        yield from self._decoded_blocks(source, record)

    def _decoded_blocks(self, source, record):
        checksum, produced = 1, 0
        for segment in record.segments:
            blocks = self._blocks(source, segment.offset, segment.stored)
            decoded = self._inflate(blocks, segment.original) if segment.method else blocks
            for block in decoded:
                produced += len(block)
                checksum = zlib.adler32(block, checksum)
                yield block
        if produced != record.original or checksum != record.checksum:
            _fail("checksum", "XP3 member size/checksum mismatch; custom filters are unsupported")

    def read_member(self, source, index, member_key, output, config):
        proof = self._checked(source, index, config)
        if slot := localized.VARIANTS.get(proof[9]):
            localized.verify_stock(self, source, self._index_from_facts(proof), slot)
        if proof[9] in SEVEN_REVISIONS:
            from . import seven_days_revision
            seven_days_revision.verify(self, source, self._index_from_facts(proof))
        if proof[9] in chrono_revision.VARIANTS:
            chrono_revision.verify(self, source, self._index_from_facts(proof))
        record = self._selected_record(proof, member_key)
        _empty_output(source, output)
        self._checked(source, index, config)
        written = _write(output, b"", 0)
        for block in self._member_blocks(source, record, proof[9]):
            written = _write(output, block, written)
        self._checked(source, index, config)

    def _batch_native_digest(self, source, record):
        digest = sha256()
        for segment in record.segments:
            digest.update(struct.pack('<QQ', segment.offset, segment.stored))
            for block in self._blocks(source, segment.offset, segment.stored):
                digest.update(block)
        return digest.digest()

    def _batch_payload_digest(self, source, record):
        digest = sha256()
        for block in self._member_blocks(source, record):
            digest.update(block)
        return digest.digest()

    def read_members(self, source, index, member_keys, open_output, config):
        """Checksum-gated provisional batch; close native and public proofs.

        Consumers must not publish results before this call returns. Capture
        private records and hash native and decoded bodies before callbacks;
        recheck them after all callbacks, including previously emitted members.
        """
        captured_config = self._configuration(config)
        proof = self._checked(source, index, captured_config)
        if slot := localized.VARIANTS.get(proof[9]):
            localized.verify_stock(self, source, self._index_from_facts(proof), slot)
        if proof[9] in SEVEN_REVISIONS:
            from . import seven_days_revision
            seven_days_revision.verify(self, source, self._index_from_facts(proof))
        if proof[9] in chrono_revision.VARIANTS:
            chrono_revision.verify(self, source, self._index_from_facts(proof))
        if (type(member_keys) is not tuple or len(member_keys) > MAX_MEMBERS
                or any(type(key) is not str for key in member_keys)
                or len(set(member_keys)) != len(member_keys) or not callable(open_output)):
            _fail('contract', 'XP3 batch needs bounded unique keys and an output factory')
        facts = tuple((key, self._selected_record(proof, key)) for key in member_keys)
        def measure_payload(record):
            if not slot:
                return self._batch_payload_digest(source, record)
            # The exact localized stock was checked above. These records
            # are admitted with native size and checksum checks as well.
            digest = sha256()
            for block in self._decoded_blocks(source, record):
                digest.update(block)
            return digest.digest()

        primary = None
        try:
            expected = tuple((self._batch_native_digest(source, record),
                              measure_payload(record)) for _, record in facts)
            for (_, record), (native_digest, _) in zip(facts, expected, strict=True):
                if self._batch_native_digest(source, record) != native_digest:
                    _fail('conflict', 'XP3 native member changed during batch admission')
            if self._checked(source, index, config) != proof:
                _fail('conflict', 'XP3 metadata changed before batch output')
            for (key, record), (native_digest, payload_digest) in zip(facts, expected, strict=True):
                self._check()
                with open_output(key) as output:
                    _empty_output(source, output)
                    written = _write(output, b'', 0)
                    actual = sha256()
                    for block in self._member_blocks(source, record, proof[9]):
                        actual.update(block)
                        written = _write(output, block, written)
                    if actual.digest() != payload_digest:
                        _fail('conflict', 'XP3 member changed during batch output')
            for (_, record), (native_digest, payload_digest) in zip(facts, expected, strict=True):
                if (self._batch_native_digest(source, record) != native_digest
                        or measure_payload(record) != payload_digest):
                    _fail('conflict', 'XP3 native member changed during batch callbacks')
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                if self._configuration(config) != captured_config or self._checked(source, index, config) != proof:
                    _fail('conflict', 'XP3 metadata or configuration changed during batch callbacks')
            except BaseException as error:
                if primary is None:raise
                primary.add_note('XP3 batch metadata closure also failed: ' + type(error).__name__)
    def _verify_replacements(self, plans):
        for stream, length, expected in plans.values():
            self._check()
            if _size(stream) != length:
                _fail("conflict", "XP3 replacement length changed after measurement")
            digest = sha256()
            for block in self._blocks(stream, 0, length):
                digest.update(block)
            if digest.digest() != expected or _size(stream) != length:
                _fail("conflict", "XP3 replacement bytes changed after measurement")

    def _replay_local(self, source, index, captured, output, slot):
        """Flatten a verified local revision back onto its exact stock.

        Calling the ordinary stock writer rechecks each old and new edit
        against its original record. A second generation never becomes
        part of the authenticated prefix or a new source of permissions.
        """
        state = index.state
        large = localized.large_revision(slot)
        ceiling = localized.large_revision_limit(slot) if large else localized.revision_limit(slot, state.variant)
        localized.require(localized.reeditable(slot, state.variant)
                          and slot.size < state.size <= ceiling)
        stock = localized._Stock(source, slot.size, localized._POINTER.get(slot.title, 23))
        config = {'variant': slot.variant}
        base = self.inspect(stock, config)
        pending = {}
        for member in index.members:
            original = base.member(member.key)
            if member.key not in captured and original.state.raw != member.state.raw:
                if large:
                    # The verified contiguous tail can exceed the old RAM budget.
                    # Keep one seekable view per stored replacement, not a byte copy.
                    from .kunado_revision import _Slice
                    segment, = member.state.segments
                    localized.require(segment.method == 0 and member.state.stored == member.size)
                    pending[member.key] = _Slice(source, segment.offset, member.size, None)
                else:
                    pending[member.key] = BytesIO(b''.join(self._decoded_blocks(source, member.state)))
        pending.update(captured)
        limited = state.variant in localized.REVISIONS or state.variant in localized.BASE_REVISIONS
        limit = localized.revision_limit(slot, state.variant) if limited else MAX_ARCHIVE
        self._rebuild(stock, base, pending, output, config, limit)

    def rebuild(self, source, index, replacements, output, config):
        # Select by the inspected variant. Keep the original config object
        # live for _checked() before and after each caller-supplied callback.
        variant = (index.state.variant if type(index) is ArchiveIndex
                   and type(index.state) is _Snapshot and type(index.state.variant) is str else None)
        if variant in SEVEN_REVISIONS:
            from . import seven_days_revision
            return seven_days_revision.rebuild(self, source, index, replacements, output, config)
        if variant in chrono_revision.VARIANTS:
            return chrono_revision.rebuild(self, source, index, replacements, output, config)
        self._rebuild(source, index, replacements, output, config, MAX_ARCHIVE)

    def _rebuild(self, source, index, replacements, output, config, limit):
        original_index = index
        self._checked(source, original_index, config)
        if not isinstance(replacements, Mapping):
            _fail("stream", "XP3 rebuild needs a separate output and replacement stream mapping")
        captured = {}
        for key in replacements:
            self._check()
            if (type(key) is not str or len(key) != 13 or not key.startswith("member-")
                    or not key[7:].isascii() or not key[7:].isdecimal()):
                _fail("unknown_member", "XP3 replacement keys must be bounded canonical strings")
            if key in captured or len(captured) >= MAX_MEMBERS:
                _fail("limit", "XP3 replacement mapping exceeds its unique member budget")
            captured[key] = replacements[key]
        index = self._index_from_facts(self._checked(source, original_index, config))
        state = index.state
        _empty_output(source, output)
        slot = localized.VARIANTS.get(state.variant)
        if slot:
            localized.verify_stock(self, source, index, slot)
            localized.require(state.size == slot.size or not captured
                              or localized.reeditable(slot, state.variant))
            if state.variant in localized.REVISIONS or state.variant in localized.BASE_REVISIONS:
                localized.require(not localized.shared_keys(state.variant).intersection(captured))
        for key, stream in captured.items():
            index.member(key)
            if _aliases(stream, source) or _aliases(stream, output):
                _fail("stream", "XP3 replacement streams must be separate from source and output")
        self._checked(source, original_index, config)
        changed, plans = {}, {}
        if state.variant in MARKED_VARIANTS:
            lengths = {key: _size(stream) for key, stream in captured.items()}
            check_plain_shape(index, lengths, all_entries=state.variant == NOTICE_VARIANT)
        for key, stream in captured.items():
            member = index.member(key)
            length = _size(stream)
            if state.variant in MARKED_VARIANTS and length != lengths[key]:
                _fail("conflict", "XP3 replacement changed after the aggregate size check")
            if length > MAX_MEMBER:
                _fail("limit", "XP3 replacement exceeds the 256 MiB member budget")
            original_digest = sha256()
            for block in self._member_blocks(source, member.state, state.variant):
                original_digest.update(block)
            checksum, digest = 1, sha256()
            for block in self._blocks(stream, 0, length):
                checksum = zlib.adler32(block, checksum)
                digest.update(block)
            measured = digest.digest()
            plans[key] = (stream, length, measured)
            equal = length == member.size and measured == original_digest.digest()
            if not equal:
                if slot and state.size == slot.size:
                    localized.require(length <= 32 * 1024**2)
                    candidate = self._read(stream, 0, length)
                    localized.require(sha256(candidate).digest() == measured)
                    localized.verify_edit(self, source, state, member.state, candidate, slot)
                changed[key] = (stream, length, checksum, measured)
        if changed and state.unknown:
            _fail("variant", "XP3 unknown chunks may depend on offsets; edited rebuilding is unsupported")
        if state.variant in MARKED_VARIANTS:
            self._verify_plain(source, index, changed)
        self._verify_replacements(plans)
        self._checked(source, original_index, config)
        written = _write(output, b"", 0)
        if not changed:
            for block in self._blocks(source, 0, state.size):
                written = _write(output, block, written)
            self._verify_replacements(plans)
            self._checked(source, original_index, config)
            return
        if slot and state.size != slot.size:
            self._replay_local(source, index, captured, output, slot)
            self._verify_replacements(plans)
            self._checked(source, original_index, config)
            localized.verify_stock(self, source, index, slot)
            return
        offsets = {}
        position = state.size
        for member in index.members:
            if member.key in changed:
                offsets[member.key] = position
                position += changed[member.key][1]
        if position > MAX_ARCHIVE:
            _fail("limit", "XP3 rebuilt archive exceeds the archive budget")
        file_chunks = {}
        for member in index.members:
            if member.key not in changed:
                continue
            _, length, checksum, _ = changed[member.key]
            children = []
            for tag, payload, raw in member.state.chunks:
                if tag == b"info":
                    payload = struct.pack("<IQQ", member.state.flags, length, length) + payload[20:]
                elif tag == b"segm":
                    payload = struct.pack("<IQQQ", 0, offsets[member.key], length, length)
                elif tag == b"adlr":
                    payload = struct.pack("<I", checksum)
                children.append(_chunk(tag, payload))
            file_chunks[member.key] = _chunk(b"File", b"".join(children))
        rebuilt_blocks = []
        stored_total = expanded_total = 0
        for block in state.blocks:
            new_index = b"".join(file_chunks.get(f"member-{ordinal:06d}", raw) if ordinal is not None else raw
                                 for _, raw, ordinal in block.chunks)
            expanded_total += len(new_index)
            if block.flag & 1:
                encoded = zlib.compress(new_index)
                index_bytes = bytes([block.flag]) + struct.pack("<QQ", len(encoded), len(new_index)) + encoded
                stored_total += len(encoded)
            else:
                index_bytes = bytes([block.flag]) + struct.pack("<Q", len(new_index)) + new_index
                stored_total += len(new_index)
            if stored_total > MAX_INDEX or expanded_total > MAX_INDEX:
                _fail("limit", "XP3 rebuilt index chain exceeds its combined budget")
            rebuilt_blocks.append(index_bytes)
        chain_size = sum(len(raw) + (8 if block.flag & 0x80 else 0)
                         for raw, block in zip(rebuilt_blocks, state.blocks))
        if (slot in localized._MARCO_LOCAL or state.variant in localized.REVISIONS
                or state.variant in localized.BASE_REVISIONS):
            localized.require(position + chain_size <= localized.revision_limit(slot, state.variant))
        if localized.large_revision(slot):
            localized.require(position + chain_size <= localized.large_revision_limit(slot))
        if position + chain_size > limit:
            _fail("limit", "XP3 rebuilt archive exceeds its budget")
        # Only the original 8-byte index pointer changes. Existing payload,
        # padding and former index stay at their original byte offsets.
        written = _write(output, self._read(source, 0, 11) + struct.pack("<Q", position), written)
        for block in self._blocks(source, 19, state.size - 19):
            written = _write(output, block, written)
        for member in index.members:
            if member.key in changed:
                stream, length, expected_checksum, expected_digest = changed[member.key]
                actual_checksum, digest = 1, sha256()
                for block in self._blocks(stream, 0, length):
                    actual_checksum = zlib.adler32(block, actual_checksum)
                    digest.update(block)
                    written = _write(output, block, written)
                if (actual_checksum != expected_checksum or digest.digest() != expected_digest
                        or _size(stream) != length):
                    _fail("conflict", "XP3 replacement changed while rebuilding")
        for index_bytes, block in zip(rebuilt_blocks, state.blocks):
            written = _write(output, index_bytes, written)
            position += len(index_bytes)
            if block.flag & 0x80:
                position += 8
                written = _write(output, struct.pack("<Q", position), written)
        self._verify_replacements(plans)
        self._checked(source, original_index, config)
