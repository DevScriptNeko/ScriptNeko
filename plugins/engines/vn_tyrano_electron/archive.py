"""Original bounded packed ASAR transport. SPDX-License-Identifier: GPL-3.0-only

Facts: electron/asar README at fde819a77fea5f6ca4f5f774cc78e033c04efc9f.
No upstream implementation is copied. No integrity/fuse/executable modifications.
"""
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass, fields, is_dataclass
from hashlib import sha256
import json
import os
import struct
import sys
import tempfile
from threading import RLock, local
from types import MappingProxyType
import unicodedata

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

VARIANT = "asar-packed-electron7-no-integrity-v1"
CHUNK = 65536
MAX_ARCHIVE = 16 * 1024**3
MAX_INDEX = 32 * 1024**2
MAX_MEMBER = 256 * 1024**2
MAX_MEMBERS = 100000
MAX_CACHE_BYTES = 128 * 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


def length(source):
    try:
        position = source.tell()
        source.seek(0, 2)
        size = source.tell()
        source.seek(position)
    except (OSError, ValueError, TypeError, AttributeError) as error:
        raise GameAssetError("stream", "ASAR needs seekable binary streams") from error
    if type(size) is not int or not 0 <= size <= MAX_ARCHIVE:
        fail("limit", "ASAR stream exceeds 16 GiB")
    return size


def alias(first, second):
    if first is second:
        return True
    try:
        left, right = os.fstat(first.fileno()), os.fstat(second.fileno())
        return bool(left.st_ino and (left.st_dev, left.st_ino) == (right.st_dev, right.st_ino))
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def same(first, second, depth=0):
    if depth > 128 or type(first) is not type(second):
        return False
    if is_dataclass(second):
        return all(same(getattr(first, field.name, None), getattr(second, field.name), depth + 1)
                   for field in fields(second))
    if type(second) is tuple:
        return len(first) == len(second) and all(same(a, b, depth + 1) for a, b in zip(first, second))
    if isinstance(second, Mapping):
        return set(first) == set(second) and all(same(first[key], second[key], depth + 1) for key in second)
    return first == second


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail("index", "Duplicate ASAR metadata property")
        result[key] = value
    return result


def primitive_bytes(value):
    """Conservative retained heap size; only immutable metadata primitives."""
    stack, seen, amount = [value], set(), 0
    while stack:
        item = stack.pop()
        identity = id(item)
        if identity in seen:
            continue
        seen.add(identity)
        if type(item) not in (tuple, bytes, str, int, bool, type(None)):
            fail("index", "ASAR cache facts must remain immutable primitives")
        amount += sys.getsizeof(item)
        if amount > MAX_CACHE_BYTES:
            fail("limit", "ASAR retained metadata exceeds 128 MiB")
        if type(item) is tuple:
            stack.extend(item)
    return amount


def decode_header(raw):
    try:
        return json.loads(raw.decode("utf-8", "strict"), object_pairs_hook=unique,
                          parse_constant=lambda _: fail("index", "Nonfinite ASAR metadata"))
    except GameAssetError:
        raise
    except (UnicodeError, ValueError, TypeError, RecursionError) as error:
        raise GameAssetError("index", "Invalid bounded UTF-8 ASAR metadata") from error


@dataclass(frozen=True)
class Entry:
    path: tuple
    offset: int
    size: int
    executable: bool | None


@dataclass(frozen=True)
class Snapshot:
    size: int
    payload_start: int
    raw_header: bytes
    signature: bytes
    entries: tuple


class Projection:
    """Seekable immutable plan over header, original opaque data and frozen edits."""
    def __init__(self, parts):
        self.parts = tuple(parts)
        self.position = 0
        self.size = sum(size for _, _, size in self.parts)

    def tell(self):
        return self.position

    def seek(self, value, whence=0):
        if type(value) is not int or whence not in (0, 1, 2):
            fail("stream", "Invalid planned ASAR seek")
        position = value + (self.position if whence == 1 else self.size if whence == 2 else 0)
        if position < 0:
            fail("stream", "Invalid planned ASAR position")
        self.position = position
        return position

    def read(self, size=-1):
        if type(size) is not int or not 0 <= size <= CHUNK:
            fail("stream", "Planned ASAR reads must be bounded")
        result = bytearray()
        cursor = 0
        for source, offset, count in self.parts:
            if len(result) == size or self.position >= self.size:
                break
            end = cursor + count
            if cursor <= self.position < end:
                requested = min(size - len(result), end - self.position)
                local = self.position - cursor
                if type(source) is bytes:
                    raw = source[offset + local:offset + local + requested]
                else:
                    source.seek(offset + local)
                    raw = source.read(requested)
                if type(raw) is not bytes or len(raw) != requested:
                    fail("stream", "An immutable ASAR plan input changed")
                result.extend(raw)
                self.position += requested
            cursor = end
        return bytes(result)


class AsarArchiveCodec:
    api_version = 1
    codec_id = "vn_tyrano_electron:asar"
    version = "1.0.0"
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        # Only immutable validated primitive facts, keyed by complete fresh
        # literal header bytes plus length. Public dataclasses are never cached.
        self._metadata_cache = None
        self._prior_metadata_cache = None
        self._metadata_cache_bytes = 0
        self._prior_metadata_cache_bytes = 0
        self._cache_lock = RLock()
        self._batch_state = local()

    def reuse_facts(self, raw_header, size):
        # Host export verification alternates original and emitted streams.
        # Retain only two immutable fact sets; fresh complete bytes and length
        # select them, never a pathname, stream identity, mtime or digest.
        with self._cache_lock:
            if self._metadata_cache is not None and self._metadata_cache[:2] == (raw_header, size):
                return self._metadata_cache
            if self._prior_metadata_cache is not None and self._prior_metadata_cache[:2] == (raw_header, size):
                self._metadata_cache, self._prior_metadata_cache = self._prior_metadata_cache, self._metadata_cache
                self._metadata_cache_bytes, self._prior_metadata_cache_bytes = self._prior_metadata_cache_bytes, self._metadata_cache_bytes
                return self._metadata_cache
        return None

    def store_facts(self, candidate, candidate_bytes):
        with self._cache_lock:
            existing = self.reuse_facts(candidate[0], candidate[1])
            if existing is not None:
                return existing
            if candidate_bytes + self._metadata_cache_bytes <= MAX_CACHE_BYTES:
                self._prior_metadata_cache = self._metadata_cache
                self._prior_metadata_cache_bytes = self._metadata_cache_bytes
            else:
                self._prior_metadata_cache = None
                self._prior_metadata_cache_bytes = 0
            self._metadata_cache, self._metadata_cache_bytes = candidate, candidate_bytes
            return candidate

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            fail("config", "Select the explicitly qualified Electron7 packed ASAR variant")

    def blocks(self, source, offset, count):
        try:
            source.seek(offset)
            while count:
                self.check()
                requested = min(CHUNK, count)
                raw = source.read(requested)
                if type(raw) is not bytes or not 0 < len(raw) <= requested:
                    fail("stream", "ASAR input is truncated or violates bounded reads")
                count -= len(raw)
                yield raw
        except GameAssetError:
            raise
        except (OSError, ValueError, TypeError, AttributeError) as error:
            raise GameAssetError("stream", "ASAR binary input cannot be read") from error

    def read(self, source, offset, count):
        return b"".join(self.blocks(source, offset, count))

    @staticmethod
    def write(output, raw):
        try:
            count = output.write(raw)
            if type(count) is not int or count != len(raw):
                fail("stream", "ASAR output rejected a complete block")
        except GameAssetError:
            raise
        except (OSError, ValueError, TypeError, AttributeError) as error:
            raise GameAssetError("stream", "ASAR binary output cannot be written") from error

    def header(self, source, config):
        self.validate_config(config)
        self.check()
        size = length(source)
        if size < 16:
            fail("variant", "ASAR needs the complete ordinary Pickle header")
        prefix = self.read(source, 0, 16)
        first_payload, header_size, string_payload, json_size = struct.unpack("<4I", prefix)
        if (first_payload != 4 or not 8 <= header_size <= MAX_INDEX or header_size % 4
                or string_payload != header_size - 4 or not 2 <= json_size <= header_size - 8
                or header_size + 8 > size or (json_size + 3) // 4 * 4 != header_size - 8):
            fail("variant", "Unknown ASAR Pickle/JSON framing")
        body = self.read(source, 16, header_size - 8)
        if any(body[json_size:]):
            fail("variant", "Unknown ASAR header padding")
        raw_header = prefix + body
        return size, header_size + 8, raw_header, json_size

    def inspect_facts(self, source, config):
        size, payload_start, raw_header, json_size = self.header(source, config)
        cached = self.reuse_facts(raw_header, size)
        if cached is not None:
            return cached
        metadata = decode_header(raw_header[16:16 + json_size])
        if type(metadata) is not dict or set(metadata) != {"files"}:
            fail("variant", "ASAR root requires exactly the ordinary files tree")
        members, entries, portable, nodes, spans = [], [], set(), [0], []
        def walk(directory, path=()):
            self.check()
            if type(directory) is not dict or len(path) > 64:
                fail("limit", "ASAR directory depth or shape exceeds limits")
            for name, item in directory.items():
                self.check()
                nodes[0] += 1
                if nodes[0] > MAX_MEMBERS * 2 or type(name) is not str or not name or any(c in name for c in "/\\\0"):
                    fail("name", "Invalid bounded ASAR directory name")
                parts = (*path, name)
                full_name = "/".join(parts)
                # SDK name rules also cover directory-only and empty-directory paths.
                try:
                    ArchiveMember("directory-check", full_name, 0)
                except UnicodeError as error:
                    raise GameAssetError("name", "ASAR names require valid portable Unicode") from error
                folded = unicodedata.normalize("NFC", full_name).casefold()
                if folded in portable:
                    fail("duplicate", "Case/normalization-colliding ASAR path")
                portable.add(folded)
                if type(item) is not dict:
                    fail("index", "Invalid ASAR directory entry")
                if "integrity" in item or "link" in item or item.get("unpacked", False) is not False:
                    fail("protected", "Integrity, links and unpacked ASAR variants are unsupported")
                if "files" in item:
                    if set(item) != {"files"}:
                        fail("variant", "Unknown ASAR directory properties")
                    walk(item["files"], parts)
                    continue
                if not {"offset", "size"} <= set(item) <= {"offset", "size", "executable", "unpacked"}:
                    fail("variant", "Unknown ASAR file properties")
                offset, count = item["offset"], item["size"]
                if (type(offset) is not str or not offset.isascii() or not offset.isdecimal()
                        or len(offset) > 20 or len(offset) > 1 and offset[0] == "0"):
                    fail("index", "ASAR offsets require canonical decimal uint64 strings")
                offset = int(offset)
                executable = item.get("executable")
                if ("executable" in item and type(executable) is not bool
                        or "unpacked" in item and type(item["unpacked"]) is not bool
                        or type(count) is not int or not 0 <= count <= MAX_MEMBER
                        or offset >= 1 << 64 or offset > size - payload_start
                        or count > size - payload_start - offset):
                    fail("bounds", "ASAR member extent/properties exceed the admitted bounds")
                entry = Entry(parts, offset, count, executable)
                entries.append(entry)
                members.append(ArchiveMember(f"member-{len(members):06d}", full_name, count, entry))
                if len(members) > MAX_MEMBERS:
                    fail("limit", "ASAR exceeds the member-count budget")
                if count:
                    spans.append((offset, offset + count))
        walk(metadata["files"])
        spans.sort()
        if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
            fail("overlap", "Aliased/overlapping ASAR members are outside this explicit variant")
        candidate = (raw_header, size,
                     tuple((entry.path, entry.offset, entry.size, entry.executable) for entry in entries))
        candidate_bytes = primitive_bytes(candidate)
        return self.store_facts(candidate, candidate_bytes)

    def inspect(self, source, config):
        return self.frozen_index(self.inspect_facts(source, config))

    def checked(self, source, index, config, *, freeze=False):
        if type(index) is not ArchiveIndex:
            fail("index", "An ASAR operation requires its canonical public index")
        retained = self.inspect_facts(source, config)
        raw_header, size, facts = retained
        payload_start = len(raw_header)
        state = index.state
        if (type(index.api_version) is not int or index.api_version != 1
                or type(index.codec_id) is not str or index.codec_id != self.codec_id
                or type(state) is not Snapshot or type(state.size) is not int or state.size != size
                or type(state.payload_start) is not int or state.payload_start != payload_start
                or type(state.raw_header) is not bytes or state.raw_header != raw_header
                or type(state.signature) is not bytes or state.signature != sha256(raw_header).digest()
                or type(state.entries) is not tuple or len(state.entries) != len(facts)
                or type(index.members) is not tuple or len(index.members) != len(facts)
                or type(index._members_by_key) is not MappingProxyType
                or len(index._members_by_key) != len(facts)):
            fail("conflict", "ASAR metadata or any derived snapshot field changed")
        for number, (member, entry, fact) in enumerate(zip(index.members, state.entries, facts)):
            self.check()
            path, offset, count, executable = fact
            def valid(value):
                return (type(value) is Entry and type(value.path) is tuple
                        and all(type(part) is str for part in value.path) and value.path == path
                        and type(value.offset) is int and value.offset == offset
                        and type(value.size) is int and value.size == count
                        and type(value.executable) is type(executable) and value.executable == executable)
            if (not valid(entry) or type(member) is not ArchiveMember or not valid(member.state)
                    or type(member.key) is not str or member.key != f"member-{number:06d}"
                    or type(member.name) is not str or member.name != "/".join(path)
                    or type(member.size) is not int or member.size != count
                    or index._members_by_key.get(member.key) is not member):
                fail("conflict", "ASAR derived member facts differ from freshly verified metadata")
        return retained if freeze else index

    def read_member(self, source, index, member_key, output, config):
        if type(member_key) is not str:
            fail("unknown_member", "ASAR member keys must be strings")
        retained = self.checked(source, index, config, freeze=True)
        if (len(member_key) != 13 or not member_key.startswith("member-")
                or not member_key[7:].isascii() or not member_key[7:].isdecimal()):
            fail("unknown_member", "Unknown ASAR member key")
        number = int(member_key[7:])
        if number >= len(retained[2]):
            fail("unknown_member", "Unknown ASAR member key")
        _, offset, count, _ = retained[2][number]
        # Capture primitives before output.fileno()/write() can invoke caller
        # callbacks. Public frozen records can still be forcibly mutated by a
        # callback; that must never redirect the bytes selected for this read.
        absolute_offset = len(retained[0]) + offset
        if alias(source, output):
            fail("stream", "ASAR member output must differ from its source")
        self.write(output, b"")
        for raw in self.blocks(source, absolute_offset, count):
            self.write(output, raw)
        self.checked(source, index, config)

    def read_members(self, source, index, member_keys, open_output, config):
        """Freeze ordered primitive selections once; never trust callback aliases.

        Fresh complete literal header and stream length checks surround each
        output callback. Full public index validation surrounds the operation;
        selected offsets/counts never come from caller records after capture.
        """
        if getattr(self._batch_state, "active", False):
            fail("stream", "ASAR batch callbacks cannot reenter the same codec batch")
        self._batch_state.active = True
        try:
            self._read_members(source, index, member_keys, open_output, config)
        finally:
            self._batch_state.active = False

    def _read_members(self, source, index, member_keys, open_output, config):
        retained = self.checked(source, index, config, freeze=True)
        if (type(member_keys) not in (tuple, list) or len(member_keys) > MAX_MEMBERS
                or not callable(open_output)):
            fail("unknown_member", "ASAR batch needs bounded ordered keys and an output factory")
        keys = tuple(member_keys)
        if any(type(key) is not str for key in keys) or len(set(keys)) != len(keys):
            fail("unknown_member", "ASAR batch keys must be unique immutable strings")
        selected = []
        for key in keys:
            if (len(key) != 13 or not key.startswith("member-")
                    or not key[7:].isascii() or not key[7:].isdecimal()):
                fail("unknown_member", "Unknown ASAR batch member key")
            number = int(key[7:])
            if number >= len(retained[2]):
                fail("unknown_member", "Unknown ASAR batch member key")
            _, offset, count, _ = retained[2][number]
            selected.append((key, len(retained[0]) + offset, count))
        selected = tuple(selected)

        def fresh_header():
            current = self.inspect_facts(source, config)
            if current[0] != retained[0] or current[1] != retained[1]:
                fail("conflict", "ASAR literal header or stream length changed during batch")

        for key, offset, count in selected:
            self.check()
            fresh_header()
            with open_output(key) as output:
                if alias(source, output):
                    fail("stream", "ASAR batch output must differ from its source")
                self.write(output, b"")
                fresh_header()
                for raw in self.blocks(source, offset, count):
                    self.write(output, raw)
                fresh_header()
            fresh_header()
        self.checked(source, index, config)

    def frozen_index(self, retained):
        """Private records from validated primitive facts, never caller aliases."""
        header, size, facts = retained
        entries = tuple(Entry(path, offset, count, executable) for path, offset, count, executable in facts)
        members = tuple(ArchiveMember(f"member-{number:06d}", "/".join(entry.path), entry.size, entry)
                        for number, entry in enumerate(entries))
        return ArchiveIndex(self.codec_id, members, Snapshot(size, len(header), header, sha256(header).digest(), entries))

    def rebuild(self, source, index, replacements, output, config):
        canonical = index
        private = self.frozen_index(self.checked(source, index, config, freeze=True))
        if not isinstance(replacements, Mapping) or alias(source, output):
            fail("stream", "ASAR rebuild needs a separate output and replacement stream map")
        if any(type(key) is not str for key in replacements):
            fail("unknown_member", "ASAR replacement keys must be strings")
        if len(replacements) > MAX_MEMBERS:
            fail("limit", "ASAR replacement count exceeds its member budget")
        try:
            output.seek(0, 2)
            if output.tell() != 0:
                fail("stream", "ASAR rebuild requires a separate empty output")
        except AttributeError:
            # Host-owned digest sinks may expose write only.
            pass
        state = private.state
        with ExitStack() as stack:
            changed = {}
            for key, incoming in replacements.items():
                self.check()
                member = private.member(key)
                if alias(incoming, source) or alias(incoming, output):
                    fail("stream", "ASAR replacement streams must be separate")
                count = length(incoming)
                if count > MAX_MEMBER:
                    fail("limit", "ASAR replacement exceeds 256 MiB")
                frozen = stack.enter_context(tempfile.SpooledTemporaryFile(max_size=1024**2))
                digest = sha256()
                equal = count == member.size
                position = 0
                for raw in self.blocks(incoming, 0, count):
                    self.write(frozen, raw)
                    digest.update(raw)
                    if equal:
                        original = self.read(source, state.payload_start + member.state.offset + position, len(raw))
                        equal = original == raw
                    position += len(raw)
                if length(incoming) != count:
                    fail("conflict", "ASAR replacement length changed during freeze")
                repeated = sha256()
                for raw in self.blocks(incoming, 0, count):
                    repeated.update(raw)
                if repeated.digest() != digest.digest():
                    fail("conflict", "ASAR replacement bytes changed during freeze")
                if not equal:
                    changed[key] = (frozen, count, digest.digest())
            self.checked(source, canonical, config)
            if not changed:
                for raw in self.blocks(source, 0, state.size):
                    self.write(output, raw)
                self.checked(source, canonical, config)
                return
            metadata = decode_header(state.raw_header[16:16 + struct.unpack_from("<I", state.raw_header, 12)[0]])
            cursor = state.size - state.payload_start
            appended = []
            expected_entries = []
            for member in private.members:
                entry = member.state
                selected = changed.get(member.key)
                if selected is None:
                    expected_entries.append(entry)
                    continue
                frozen, count, digest = selected
                item = metadata
                for component in entry.path:
                    item = item["files"][component]
                item["offset"] = str(cursor)
                item["size"] = count
                expected_entries.append(Entry(entry.path, cursor, count, entry.executable))
                appended.append((frozen, 0, count))
                cursor += count
                if cursor > MAX_ARCHIVE:
                    fail("limit", "Changed ASAR exceeds 16 GiB")
                # The private spool is rehashed before planned publication.
                repeated = sha256()
                for raw in self.blocks(frozen, 0, count):
                    repeated.update(raw)
                if repeated.digest() != digest:
                    fail("conflict", "ASAR immutable replacement spool changed")
            encoded = json.dumps(metadata, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
            padded = (len(encoded) + 3) // 4 * 4
            if padded + 8 > MAX_INDEX:
                fail("limit", "Changed ASAR header exceeds 32 MiB")
            header_size = padded + 8
            header = struct.pack("<4I", 4, header_size, header_size - 4, len(encoded)) + encoded + b"\0" * (padded - len(encoded))
            parts = [(header, 0, len(header)), (source, state.payload_start, state.size - state.payload_start), *appended]
            plan = Projection(parts)
            if plan.size > MAX_ARCHIVE:
                fail("limit", "Changed ASAR exceeds 16 GiB")
            # Reparse the complete emitted plan before any caller output. It has
            # one source of bytes for both validation and subsequent publication.
            verified = self.inspect(plan, config)
            if (verified.state.entries != tuple(expected_entries)
                    or tuple(member.name for member in verified.members) != tuple(member.name for member in private.members)):
                fail("index", "Changed ASAR plan does not preserve its declared member set")
            for raw in self.blocks(plan, 0, plan.size):
                self.write(output, raw)
            self.checked(source, canonical, config)
