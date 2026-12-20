"""Exact typed native facts, never persistent caller objects.

SPDX-License-Identifier: GPL-3.0-only

The schema is deliberately closed. Byte fields are represented in retained proof
bytes by length and SHA-256, including complete opaque metadata and prefixes.
The operation-private clone may share exact immutable builtin byte/string values;
it never shares a caller dataclass, tuple, lookup mapping or source stream.
"""
from collections import OrderedDict
from hashlib import sha256
import struct
import sys
from threading import RLock
from types import MappingProxyType

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError
from .archive import _Block, _Node, _Snapshot
from .serialized import ObjectRecord, Snapshot as SerializedSnapshot
from .texture import Layout
from .texture_package import TextureRecord, Snapshot as TextureSnapshot

MAX_PROOF = 16 * 1024**2
MAX_HEAP = 32 * 1024**2
MAX_SOURCE = 512 * 1024**2
MAX_VISITS = 2_000_000
MAX_BYTE_FIELD = 32 * 1024**2 + 65536
MAX_HASH_BYTES = 128 * 1024**2
SCHEMA_ID = "private-unity-proof-v1"
LOCK_TYPE = type(RLock())
MAX_COUNTER = (1 << 63) - 1
COUNTER_HEADROOM = 128


class Oversize(Exception):
    """Cache-only bound: the original uncached implementation stays available."""


def fail(message):
    raise GameAssetError("conflict", message)


def schemas(bundle_module):
    # Explicit fields only: no reflection, dynamic classes or foreign serializer.
    return {
        ArchiveIndex: (1, ("codec_id", "members", "state", "api_version")),
        ArchiveMember: (2, ("key", "name", "size", "state")),
        _Block: (3, ("physical", "virtual", "expanded", "stored", "flags")),
        _Node: (4, ("ordinal", "offset", "size", "flags", "name")),
        _Snapshot: (5, ("size", "prefix", "size_field", "flags", "format", "aligned", "header_padding", "data_padding", "metadata_offset", "encoded_metadata", "metadata", "data_start", "data_end", "expanded", "blocks", "nodes", "members")),
        ObjectRecord: (6, ("ordinal", "path_id", "class_id", "type_id", "relative_offset", "size", "offset_field", "size_field")),
        SerializedSnapshot: (7, ("size", "format", "unity_version", "target", "data_offset", "header_size", "metadata", "prefix", "records")),
        Layout: (8, ("unity_version", "name", "width", "height", "native_format", "mip_count", "byte_count", "pixel_offset", "stream_offset", "stream_path", "metadata_end", "prefix")),
        TextureRecord: (9, ("object_key", "layout", "pixel_file", "pixel_offset", "prefix", "tail")),
        TextureSnapshot: (10, ("asset_index", "files")),
        bundle_module.Group: (11, ("asset_key", "unity_version", "resources", "aliases", "texture_index")),
        bundle_module.TextureEntry: (12, ("group", "member_key")),
        bundle_module.Snapshot: (13, ("bundle_index", "groups")),
    }


class ProofDraft:
    """Operation-local only: immutable field refs, never persistent authority."""
    def __init__(self, output, fields):
        self.output, self.fields = output, fields

    def finish(self, check=None):
        # All original caller fields have already been frozen. Only privately
        # held exact immutable bytes are examined after source/cancel callbacks.
        for raw, positions in self.fields.values():
            digest = sha256()
            for offset in range(0, len(raw), 65536):
                if check is not None:
                    check()
                digest.update(raw[offset:offset+65536])
            value = digest.digest()
            for position in positions:
                self.output[position:position+32] = value
        return bytes(self.output)


def capture_draft(index, schema):
    """Capture once before source/cancel/output callbacks; validate all aliases.

    Reference tokens bind known dataclasses and tuples: ObjectRecord -> member
    state, Node -> outer member state, and outer index.members -> state.members.
    """
    output = bytearray(b"SNUP\x01")
    memo, active = {}, set()
    visits = 0
    next_ordinal = 0
    byte_fields, unique_bytes = {}, 0

    def put(raw):
        if len(output) + len(raw) > MAX_PROOF:
            raise Oversize()
        output.extend(raw)

    def visit(value, depth=0):
        nonlocal visits, next_ordinal, unique_bytes
        visits += 1
        if depth > 128 or visits > MAX_VISITS:
            raise Oversize()
        kind = type(value)
        if value is None:
            put(b"N"); return None
        if kind is bool:
            put(b"T" if value else b"F"); return value
        if kind is int:
            if not -(1 << 127) <= value < (1 << 127):
                fail("Unity snapshot integers exceed the typed proof range")
            put(b"I" + value.to_bytes(16, "big", signed=True)); return value
        if kind is str:
            if len(value) > 262144:
                raise Oversize()
            try:
                raw = value.encode("utf-8", "strict")
            except UnicodeError as error:
                raise GameAssetError("conflict", "Unity snapshot strings must be strict UTF-8") from error
            put(b"S" + struct.pack(">I", len(raw)) + raw); return value
        if kind is bytes:
            identity = id(value)
            if len(value) > MAX_BYTE_FIELD:
                raise Oversize()
            if identity not in byte_fields:
                if unique_bytes + len(value) > MAX_HASH_BYTES:
                    raise Oversize()
                unique_bytes += len(value)
                byte_fields[identity] = (value, [])
            elif byte_fields[identity][0] is not value:
                fail("Unity immutable byte identity changed while capturing")
            put(b"B" + struct.pack(">Q", len(value)))
            byte_fields[identity][1].append(len(output))
            put(bytes(32))
            return value
        if kind is not tuple and kind not in schema:
            fail("Unity snapshot has an unknown mutable or typed field")
        identity = id(value)
        if identity in active:
            fail("Unity snapshot contains a cyclic native graph")
        if identity in memo:
            ordinal, original, private = memo[identity]
            if original is not value:
                fail("Unity snapshot object identity changed while capturing")
            put(b"R" + struct.pack(">I", ordinal))
            return private
        ordinal = next_ordinal
        next_ordinal += 1
        if kind is tuple:
            if len(value) > 100000:
                raise Oversize()
            active.add(identity)
            put(b"Q" + struct.pack(">II", ordinal, len(value)))
            private = tuple(visit(child, depth + 1) for child in value)
            active.remove(identity)
            memo[identity] = (ordinal, value, private)
            return private
        tag, names = schema[kind]
        # Retain original references only within this callback-free capture.
        active.add(identity)
        try:
            raw_values = tuple(object.__getattribute__(value, name) for name in names)
        except AttributeError as error:
            raise GameAssetError("conflict", "Unity snapshot lacks a required typed field") from error
        put(b"D" + bytes((tag,)) + struct.pack(">I", ordinal))
        values = tuple(visit(child, depth + 1) for child in raw_values)
        if kind is ArchiveIndex:
            original_members = raw_values[1]
            if type(original_members) is not tuple:
                fail("Unity snapshot members must be an exact tuple")
            try:
                lookup = object.__getattribute__(value, "_members_by_key")
            except AttributeError as error:
                raise GameAssetError("conflict", "Unity snapshot lacks its canonical lookup") from error
            if type(lookup) is not MappingProxyType:
                fail("Unity snapshot lookup has an unexpected type")
            expected = {private_member.key: original_member
                        for private_member, original_member in zip(values[1], original_members)}
            # A mapping proxy may wrap a custom liar mapping. Bound iteration by
            # the validated member count, never trust its reported length alone.
            iterator, seen = iter(lookup), set()
            for _ in range(len(expected) + 1):
                try:
                    key = next(iterator)
                except StopIteration:
                    break
                if (type(key) is not str or key in seen or key not in expected
                        or lookup[key] is not expected[key]):
                    fail("Unity snapshot lookup coverage or identity changed")
                seen.add(key)
            else:
                fail("Unity snapshot lookup exceeds the exact member count")
            if len(seen) != len(expected) or len(lookup) != len(expected):
                fail("Unity snapshot lookup lacks complete native membership")
            private = ArchiveIndex(values[0], values[1], values[2], values[3])
        else:
            private = kind(*values)
        active.remove(identity)
        memo[identity] = (ordinal, value, private)
        return private

    try:
        private = visit(index)
    except GameAssetError:
        raise
    except (AttributeError, KeyError, TypeError, ValueError, RuntimeError, OSError, OverflowError) as error:
        raise GameAssetError("conflict", "Unity snapshot fields or lookup cannot be captured safely") from error
    if type(private) is not ArchiveIndex:
        fail("Unity public snapshot must be an ArchiveIndex")
    return ProofDraft(output, byte_fields), private


def capture(index, schema):
    """Convenience for trusted cold graphs / owned diagnostics without I/O."""
    draft, private = capture_draft(index, schema)
    return draft.finish(), private


def primitive_heap(value):
    """True Python heap size of the small closed cache graph, with sharing."""
    pending, seen, total = [value], set(), 0
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current)); total += sys.getsizeof(current)
        if total > MAX_HEAP:
            raise Oversize()
        kind = type(current)
        if kind is tuple:
            pending.extend(current)
        elif kind is OrderedDict:
            for key, item in current.items():
                pending.extend((key, item))
        elif kind not in (bytes, str, int, bool, type(None)):
            fail("Unity private proof cache contains nonprimitive authority")
    return total


class ProofCache:
    def __init__(self):
        self._items = OrderedDict()
        self._lock = RLock()
        self.hits = self.misses = self.evictions = 0

    def _validate(self):
        if (type(self.__dict__) is not dict
                or set(self.__dict__) != {"_items", "_lock", "hits", "misses", "evictions"}
                or type(self._lock) is not LOCK_TYPE
                or any(type(value) is not int or not 0 <= value <= MAX_COUNTER for value in (self.hits, self.misses, self.evictions))):
            fail("Unity private proof cache retained fields are invalid")
        if type(self._items) is not OrderedDict or len(self._items) > 2:
            fail("Unity private proof cache container is invalid")
        for key, value in self._items.items():
            if (type(key) is not tuple or len(key) != 6
                    or type(key[0]) is not str or type(key[1]) is not int
                    or type(key[2]) is not bytes or len(key[2]) != 32
                    or any(type(part) is not str for part in key[3:])
                    or type(value) is not bytes or not value.startswith(b"SNUP\x01")
                    or len(value) > MAX_PROOF):
                fail("Unity private proof cache fact schema is invalid")
        # First validate the authority graph separately: only primitives belong
        # there. Then measure every retained object/key/counter/lock once.
        primitive_heap(self._items)
        pending, seen, total = [self, self.__dict__], set(), 0
        while pending:
            value = pending.pop()
            if id(value) in seen:
                continue
            seen.add(id(value)); total += sys.getsizeof(value)
            if total > MAX_HEAP:
                raise Oversize()
            if value is self or value is self._lock:
                continue
            kind = type(value)
            if kind is tuple:
                pending.extend(value)
            elif kind is OrderedDict or value is self.__dict__:
                for key, item in value.items():
                    pending.extend((key, item))
            elif kind not in (bytes, str, int, bool, type(None)):
                fail("Unity private proof cache retains an unknown object")
        return total

    def _trim(self):
        # Reserve the maximum three bounded counter-int changes, then remeasure
        # after every update too. Bookkeeping cannot push a near-cap pair over.
        while True:
            try:
                retained = self._validate()
                if retained <= MAX_HEAP - COUNTER_HEADROOM:
                    return
            except Oversize:
                pass
            if not self._items:
                fail("Unity private proof cache overhead exceeds its budget")
            self._items.popitem(last=False)
            self.evictions = min(MAX_COUNTER, self.evictions + 1)

    def get(self, key):
        with self._lock:
            self._trim()
            if key not in self._items:
                self.misses = min(MAX_COUNTER, self.misses + 1)
                self._trim(); return None
            self.hits = min(MAX_COUNTER, self.hits + 1)
            result = self._items.pop(key); self._items[key] = result
            self._trim()
            return result

    def put(self, key, proof):
        with self._lock:
            self._trim()
            self._items.pop(key, None)
            self._items[key] = proof
            while len(self._items) > 2:
                self._items.popitem(last=False)
                self.evictions = min(MAX_COUNTER, self.evictions + 1)
            self._trim()

    def stats(self):
        with self._lock:
            return {"entries": len(self._items), "retained_heap_bytes": self._validate(),
                    "hits": self.hits, "misses": self.misses, "evictions": self.evictions,
                    "proof_bytes": [len(proof) for proof in self._items.values()]}
