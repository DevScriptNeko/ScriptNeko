# SPDX-License-Identifier: GPL-3.0-only
"""Original exact plain standalone PCK transport; private candidate only.

No Godot/runtime import, executable/embedded search, encryption or resource
interpretation. Format facts and scope are documented alongside this module.
"""
from bisect import bisect_left
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import md5, sha256
import os
import re
import struct
import sys
from threading import RLock
from types import MappingProxyType
import unicodedata

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

VARIANT = 'pck-v2-godot-4.1.4-editor16-plain-v1'
EXACT_VARIANT = 'pck-v2-godot-4.1.4-editor16-plain-exact-v1'
CODEC_ID = 'vn_godot_container:pck'
MAX_EXACT_NAMES = 256
MAX_CONFIG_TEXT = 256 * 1024
CHUNK = 65536
MAX_INDEX = 32 * 1024**2
MAX_NATIVE = 250000
MAX_PUBLIC = 100000
MAX_MEMBER = 256 * 1024**2
MAX_ARCHIVE = 16 * 1024**3
MAX_BUILD_BYTES = 256 * 1024**2
MAX_CACHE_BYTES = 128 * 1024**2
MAX_CACHE_ENTRIES = 2
MAX_COUNTER = (1 << 63) - 1


def _fail(code, message):
    raise GameAssetError(code, message)


def _equal(actual, expected):
    if type(actual) is not type(expected):
        return False
    if type(expected) is tuple:
        return len(actual) == len(expected) and all(_equal(a, b) for a, b in zip(actual, expected))
    return actual == expected


def _fields(value, expected_type, names):
    # Internal constant field lists only. Exact known types have no caller
    # properties; object access also bypasses any accidental dynamic lookup.
    if type(value) is not expected_type:
        _fail('index', 'PCK public record has an unexpected type')
    try:
        return tuple(object.__getattribute__(value, name) for name in names)
    except AttributeError as error:
        raise GameAssetError('index', 'PCK public record lacks a required field') from error


def _items(value, maximum, code):
    if not isinstance(value, Mapping):
        _fail(code, 'PCK requires a bounded mapping')
    result, keys = [], set()
    try:
        for pair in value.items():
            if len(result) >= maximum or type(pair) is not tuple or len(pair) != 2:
                _fail(code, 'PCK mapping exceeds its closed envelope')
            key, item = pair
            if type(key) is not str or len(key) > 200 or key in keys:
                _fail(code, 'PCK mapping keys must be bounded unique exact strings')
            keys.add(key)
            result.append((key, item))
    except (GameAssetError, InterruptedError):
        raise
    except (AttributeError, TypeError, ValueError, OverflowError) as error:
        raise GameAssetError(code, 'PCK mapping iteration is malformed') from error
    return tuple(result)


def _exact_name(value):
    if type(value) is not str or not value or len(value) > 1024:
        _fail('config', 'PCK exact names must be bounded relative strings')
    try:
        encoded = value.encode('utf-8')
        parts = value.split('/')
        if (len(encoded) > 1024 or '\\' in value or ':' in value
                or any(ord(char) < 32 or ord(char) == 127 for char in value)
                or any(not part or part in {'.', '..'} or part.endswith((' ', '.'))
                       or len(part.encode('utf-16-le')) > 510
                       or any(char in '*?<>|"' for char in part)
                       or re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', part)
                       for part in parts)):
            _fail('config', 'PCK exact name is unsafe or outside public path limits')
    except UnicodeError as error:
        raise GameAssetError('config', 'PCK exact names require strict Unicode') from error
    return len(encoded)


def _configuration(config):
    values = dict(_items(config, 2, 'config'))
    if (set(values) == {'variant', 'projection_names'}
            and _equal(values['variant'], EXACT_VARIANT)):
        supplied = values['projection_names']
        if type(supplied) not in (list, tuple) or not 1 <= len(supplied) <= MAX_EXACT_NAMES:
            _fail('config', 'PCK exact projection requires1–256 literal names')
        names = tuple(supplied[index] for index in range(len(supplied)))
        total = len('variant') + len('projection_names') + len(EXACT_VARIANT.encode('utf-8'))
        portable = set()
        for name in names:
            total += _exact_name(name)
            if total > MAX_CONFIG_TEXT:
                _fail('config', 'PCK exact projection exceeds existing256 KiB text budget')
            comparison = unicodedata.normalize('NFC', name).casefold()
            if comparison in portable:
                _fail('config', 'PCK exact names must be portably unique')
            portable.add(comparison)
        if tuple(sorted(names)) != names:
            _fail('config', 'PCK exact names must be canonically sorted')
        return EXACT_VARIANT, names
    if set(values) != {'variant', 'projection_suffixes'} or not _equal(values['variant'], VARIANT):
        _fail('config', 'Select an exact Godot4.1.4 editor16 plain PCK variant and projection')
    supplied = values['projection_suffixes']
    if type(supplied) not in (list, tuple) or not 1 <= len(supplied) <= 16:
        _fail('config', 'PCK projection requires1–16 explicit suffixes')
    suffixes = tuple(supplied[index] for index in range(len(supplied)))
    if any(type(item) is not str or re.fullmatch(r'\.[a-z0-9_-]{1,24}', item) is None for item in suffixes):
        _fail('config', 'PCK suffixes must be literal lowercase ASCII extensions')
    if tuple(sorted(set(suffixes))) != suffixes:
        _fail('config', 'PCK suffixes must be unique and canonically sorted')
    return VARIANT, suffixes


def _size(stream):
    try:
        position = stream.tell()
        if type(position) is not int or position < 0:
            _fail('stream', 'PCK stream position must be a nonnegative integer')
        stream.seek(0, 2)
        size = stream.tell()
        stream.seek(position)
    except (GameAssetError, InterruptedError):
        raise
    except (AttributeError, OSError, TypeError, ValueError, OverflowError) as error:
        raise GameAssetError('stream', 'PCK requires seekable binary streams') from error
    if type(size) is not int or not 0 <= position <= size <= MAX_ARCHIVE:
        _fail('limit', 'PCK stream length exceeds16 GiB')
    return size


def _aliases(first, second):
    if first is second:
        return True
    try:
        left_fd, right_fd = first.fileno(), second.fileno()
        left, right = os.fstat(left_fd), os.fstat(right_fd)
        return left_fd == right_fd or bool(left.st_ino and right.st_ino and
            (left.st_dev, left.st_ino) == (right.st_dev, right.st_ino))
    except (GameAssetError, InterruptedError):
        raise
    except (AttributeError, OSError, TypeError, ValueError, OverflowError):
        return False


@dataclass(frozen=True, slots=True)
class _IndexState:
    variant: str
    selector: tuple
    source_size: int
    native_count: int
    payload_base: int
    index_sha256: str
    projected_count: int


@dataclass(frozen=True, slots=True)
class _MemberState:
    ordinal: int
    patch_offset: int
    absolute_offset: int
    md5: bytes


class GodotPCKArchiveCodec:
    api_version = 1
    codec_id = CODEC_ID
    version = '1.1.0'
    can_write = True

    def __init__(self, cancellation=None):
        self.cancellation = cancellation
        self._cache = ()
        self._cache_bytes = 0
        self._cache_lock = RLock()
        self._parse_count = 0
        self._cache_bytes = self._cache_total(())

    def _check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    def _checkpoint(self, source):
        self._check()
        # Public host stream seek performs its invocation cancellation check.
        # It reads no bytes and is never called under the metadata cache lock.
        source.seek(0, 1)

    def validate_config(self, config):
        _configuration(config)

    def _read(self, source, offset, count):
        self._check()
        try:
            source.seek(offset)
            current = source.tell()
            if type(current) is not int or current != offset:
                _fail('stream', 'PCK source seek did not reach its requested offset')
            raw = source.read(count)
        except (GameAssetError, InterruptedError):
            raise
        except (AttributeError, OSError, TypeError, ValueError, OverflowError) as error:
            raise GameAssetError('stream', 'PCK source read failed') from error
        if type(raw) is not bytes or len(raw) != count:
            _fail('truncated', 'PCK source returned an incomplete binary block')
        return raw

    def _blocks(self, source, start, count):
        end = start + count
        while start < end:
            block = self._read(source, start, min(CHUNK, end - start))
            start += len(block)
            yield block

    def _native_bytes(self, source):
        size = _size(source)
        if size < 112:
            _fail('header', 'PCK is shorter than the exact standalone header')
        header = self._read(source, 0, 100)
        if header[:4] != b'GDPC' or struct.unpack_from('<4I', header, 4) != (2, 4, 1, 4):
            _fail('version', 'PCK requires exact standalone format2 / Godot4.1.4')
        flags, base = struct.unpack_from('<IQ', header, 20)
        if flags:
            _fail('protected', 'Encrypted or unknown PCK directory flags are refused')
        if any(header[32:96]):
            _fail('header', 'PCK reserved words are not all zero')
        count = struct.unpack_from('<I', header, 96)[0]
        if not 1 <= count <= MAX_NATIVE or not 100 <= base <= min(MAX_INDEX, size) or base % 16:
            _fail('limit', 'PCK native count/index/base exceeds the exact envelope')
        if count * 48 > base - 100:
            _fail('truncated', 'PCK directory cannot contain its declared records')
        raw = header + b''.join(self._blocks(source, 100, base - 100))
        if _size(source) != size:
            _fail('source_changed', 'PCK source size changed while reading its directory')
        return size, base, count, raw

    def _weight(self, entry, source=None):
        pending, seen, total, steps = [entry], set(), 0, 0
        while pending:
            if steps % 256 == 0:
                self._check() if source is None else self._checkpoint(source)
            steps += 1
            item = pending.pop()
            if id(item) in seen:
                continue
            seen.add(id(item))
            if type(item) not in (tuple, bytes, str, int, bool, type(None)):
                _fail('index', 'PCK cache facts must be immutable builtins')
            total += sys.getsizeof(item)
            if total > MAX_CACHE_BYTES:
                return total
            if type(item) is tuple:
                pending.extend(item)
        return total

    def _cache_total(self, pairs):
        # Independently counted entries may share primitives: counting each is
        # conservative. Include the instance/dictionary/key references and
        # LRU/pair/weight/counter/lock containers. Cancellation and any external
        # callback graph are caller-owned; the dictionary reference is counted,
        # but their objects are not retained-cache data. Reserve integer growth
        # before admission so diagnostics cannot push a valid cache over cap.
        owned = object.__getattribute__(self, '__dict__')
        integer = sys.getsizeof(MAX_COUNTER)
        return (sys.getsizeof(self) + sys.getsizeof(owned) + sum(map(sys.getsizeof, owned))
                + sys.getsizeof(pairs)
                + max(integer, sys.getsizeof(self._cache_bytes)) + max(integer, sys.getsizeof(self._parse_count))
                + sys.getsizeof(self._cache_lock)
                + sum(weight + sys.getsizeof(pair) + sys.getsizeof(weight) for pair, weight in
                      ((pair, pair[1]) for pair in pairs)))

    def _reuse(self, key):
        with self._cache_lock:
            for position, pair in enumerate(self._cache):
                entry, weight = pair
                if entry[0] == key:
                    self._cache = (pair,) + self._cache[:position] + self._cache[position + 1:]
                    self._cache_bytes = self._cache_total(self._cache)
                    return entry
        return None

    def _remember(self, entry, weight):
        with self._cache_lock:
            if self._cache_total(((entry, weight),)) > MAX_CACHE_BYTES:
                return entry
            retained = tuple(pair for pair in self._cache if pair[0][0] != entry[0])
            pairs = ((entry, weight),) + retained
            pairs = pairs[:MAX_CACHE_ENTRIES]
            while pairs and self._cache_total(pairs) > MAX_CACHE_BYTES:
                pairs = pairs[:-1]
            self._cache = pairs
            self._cache_bytes = self._cache_total(pairs)
        # Authority is this pinned local result, even when oversize/evicted.
        return entry

    def _parse(self, source, size, base, count, raw, selector):
        cursor, selected, ordinals, extents, seen = 100, [], [], [], set()
        variant, values = selector
        exact = frozenset(values) if variant == EXACT_VARIANT else None
        owned = sys.getsizeof(raw)
        self._parse_count = min(self._parse_count + 1, MAX_COUNTER)
        for ordinal in range(count):
            if ordinal % 256 == 0:
                self._checkpoint(source)
                if owned + sum(map(sys.getsizeof, (selected, ordinals, extents, seen))) > MAX_BUILD_BYTES:
                    _fail('limit', 'PCK metadata builder exceeds256 MiB')
            if cursor + 4 > base:
                _fail('truncated', 'PCK name length exceeds its directory')
            length = struct.unpack_from('<I', raw, cursor)[0]
            cursor += 4
            if not 1 <= length <= 8192 or length % 4 or cursor + length + 36 > base:
                _fail('name', 'PCK padded name length is outside the exact envelope')
            encoded = raw[cursor:cursor + length]
            unpadded = encoded.rstrip(b'\0')
            if length - len(unpadded) > 3 or b'\0' in unpadded:
                _fail('name', 'PCK name has invalid zero padding')
            try:
                native = unpadded.decode('utf-8', errors='strict')
            except UnicodeError as error:
                raise GameAssetError('name', 'PCK name is not strict UTF-8') from error
            if not native.startswith('res://'):
                _fail('name', 'PCK native names must use canonical res:// paths')
            relative = native[6:]
            if (not relative or '\\' in relative or ':' in relative
                    or any(ord(char) < 32 or ord(char) == 127 for char in relative)
                    or any(not part or part in {'.', '..'} or part.endswith((' ', '.'))
                           or any(char in '*?<>|"' for char in part)
                           or re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', part)
                           for part in relative.split('/'))):
                _fail('name', 'PCK native name is unsafe or noncanonical')
            portable = unicodedata.normalize('NFC', relative).casefold()
            if portable in seen:
                _fail('duplicate', 'PCK native names collide under portable comparison')
            seen.add(portable)
            owned += sys.getsizeof(portable)
            cursor += length
            field = cursor
            offset, member_size = struct.unpack_from('<QQ', raw, cursor)
            checksum, member_flags = raw[cursor + 16:cursor + 32], struct.unpack_from('<I', raw, cursor + 32)[0]
            cursor += 36
            if member_flags:
                _fail('protected', 'Encrypted or unknown PCK member flags are refused')
            absolute = base + offset
            end = absolute + member_size
            if absolute < base or end > size:
                _fail('extent', 'PCK native extent exceeds the physical source')
            if member_size:
                extent = (absolute, end)
                extents.append(extent)
                owned += sys.getsizeof(extent) + sys.getsizeof(absolute) + sys.getsizeof(end)
            if (relative in exact if exact is not None else any(relative.endswith(suffix) for suffix in values)):
                if len(relative.encode('utf-8')) > 1024 or any(
                        len(part.encode('utf-16-le')) > 510 for part in relative.split('/')):
                    _fail('name', 'PCK projected name exceeds existing public SDK limits')
                if member_size > MAX_MEMBER or len(selected) >= MAX_PUBLIC:
                    _fail('limit', 'PCK projected members exceed existing public SDK limits')
                fact = (ordinal, relative, absolute, member_size, checksum, field)
                selected.append(fact)
                ordinals.append(ordinal)
                owned += sys.getsizeof(fact) + sum(map(sys.getsizeof, fact)) + sys.getsizeof(ordinal)
            if owned + sum(map(sys.getsizeof, (selected, ordinals, extents, seen))) > MAX_BUILD_BYTES:
                _fail('limit', 'PCK metadata builder exceeds256 MiB')
        if base != (cursor + 15) // 16 * 16 or any(raw[cursor:base]):
            _fail('alignment', 'PCK directory does not have exact editor16 zero padding')
        extents.sort()
        previous = base
        for position, (start, end) in enumerate(extents):
            if position % 256 == 0:
                self._checkpoint(source)
            if start < previous:
                _fail('overlap', 'PCK nonempty native extents overlap or alias')
            previous = end
        if owned + sum(map(sys.getsizeof, (selected, ordinals, extents, seen))) > MAX_BUILD_BYTES:
            _fail('limit', 'PCK metadata builder exceeds256 MiB')
        if exact is not None and len(selected) != len(exact):
            _fail('projection', 'PCK exact projection has requested names absent from this native source')
        key = (size, selector, raw)
        return (key, count, base, sha256(raw).hexdigest(), tuple(selected), tuple(ordinals))

    def _metadata(self, source, selector):
        size, base, count, raw = self._native_bytes(source)
        key = (size, selector, raw)
        entry = self._reuse(key)
        if entry is None:
            entry = self._parse(source, size, base, count, raw, selector)
            entry = self._remember(entry, self._weight(entry, source))
        return entry

    def _same_native(self, source, entry):
        size, base, count, raw = self._native_bytes(source)
        if (size, base, count) != (entry[0][0], entry[2], entry[1]) or raw != entry[0][2]:
            _fail('source_changed', 'PCK native metadata changed during the operation')

    @staticmethod
    def _root_state(entry):
        return (entry[0][1][0], entry[0][1][1], entry[0][0], entry[1], entry[2], entry[3], len(entry[4]))

    @staticmethod
    def _member_state(fact):
        return (fact[0], fact[5], fact[2], fact[4])

    @staticmethod
    def _key(ordinal):
        return f'pck-{ordinal:06d}'

    def inspect(self, source, config):
        selector = _configuration(config)
        entry = self._metadata(source, selector)
        members = []
        for position, fact in enumerate(entry[4]):
            if position % 256 == 0:
                self._checkpoint(source)
            members.append(ArchiveMember(self._key(fact[0]), fact[1], fact[3],
                                         _MemberState(*self._member_state(fact))))
        self._same_native(source, entry)
        return ArchiveIndex(self.codec_id, tuple(members), _IndexState(*self._root_state(entry)))

    def _root(self, index, entry):
        version, codec_id, members, state, lookup = _fields(index, ArchiveIndex,
            ('api_version', 'codec_id', 'members', 'state', '_members_by_key'))
        if (type(version) is not int or version != 1
                or type(codec_id) is not str or codec_id != self.codec_id
                or type(members) is not tuple or len(members) != len(entry[4])):
            _fail('index', 'PCK public index identity or state is invalid')
        actual = _fields(state, _IndexState, ('variant', 'selector', 'source_size', 'native_count',
                                             'payload_base', 'index_sha256', 'projected_count'))
        if not _equal(actual, self._root_state(entry)):
            _fail('index', 'PCK public index does not match current native metadata/config')
        if type(lookup) is not MappingProxyType:
            _fail('index', 'PCK public lookup is not the expected immutable envelope')
        return members, lookup

    def _position(self, entry, key):
        if type(key) is not str or re.fullmatch(r'pck-[0-9]{6}', key) is None:
            _fail('unknown_member', 'PCK member key is not a canonical projected ordinal')
        ordinal = int(key[4:])
        position = bisect_left(entry[5], ordinal)
        if position == len(entry[5]) or entry[5][position] != ordinal:
            _fail('unknown_member', 'PCK member is outside this explicit projection')
        return position

    def _selected(self, index, entry, key):
        members, lookup = self._root(index, entry)
        position = self._position(entry, key)
        fact = entry[4][position]
        try:
            lookup_size, member = len(lookup), lookup.get(key)
        except (GameAssetError, InterruptedError):
            raise
        except (AttributeError, TypeError, ValueError, OverflowError) as error:
            raise GameAssetError('index', 'PCK public selected lookup is malformed') from error
        current_members, current_lookup = self._root(index, entry)
        if (current_members is not members or current_lookup is not lookup
                or lookup_size != len(entry[4]) or member is not members[position]):
            _fail('index', 'PCK selected lookup/position is not canonical')
        name_key, name, size, state = _fields(member, ArchiveMember, ('key', 'name', 'size', 'state'))
        captured = (name_key, name, size,
                    _fields(state, _MemberState, ('ordinal', 'patch_offset', 'absolute_offset', 'md5')))
        expected = (self._key(fact[0]), fact[1], fact[3], self._member_state(fact))
        if not _equal(captured, expected):
            _fail('index', 'PCK selected member fields do not match private native facts')
        # After this point no public field/lookup can authorize a byte extent.
        return fact

    def _whole(self, index, entry):
        members, lookup = self._root(index, entry)
        pairs = _items(lookup, MAX_PUBLIC, 'index')
        if len(pairs) != len(entry[4]):
            _fail('index', 'PCK public full lookup count is invalid')
        captured_lookup = dict(pairs)
        for position, fact in enumerate(entry[4]):
            if position % 256 == 0:
                self._check()
            member = members[position]
            key = self._key(fact[0])
            if captured_lookup.get(key) is not member:
                _fail('index', 'PCK public full lookup/record is not canonical')
            name_key, name, size, state = _fields(member, ArchiveMember, ('key', 'name', 'size', 'state'))
            captured = (name_key, name, size,
                        _fields(state, _MemberState, ('ordinal', 'patch_offset', 'absolute_offset', 'md5')))
            if not _equal(captured, (key, fact[1], fact[3], self._member_state(fact))):
                _fail('index', 'PCK full public record differs from private native facts')
        current_members, current_lookup = self._root(index, entry)
        if current_members is not members or current_lookup is not lookup:
            _fail('index', 'PCK public graph changed during capture')

    def _output(self, source, output):
        if _aliases(source, output) or _size(output) != 0:
            _fail('stream', 'PCK output must be distinct, empty and positioned at zero')
        position = output.tell()
        if type(position) is not int or position != 0:
            _fail('stream', 'PCK output must be distinct, empty and positioned at zero')

    def _write(self, output, data, position):
        self._check()
        try:
            before = output.tell()
            if type(before) is not int or before != position:
                _fail('stream', 'PCK output position changed between blocks')
            count = output.write(data)
            after = output.tell()
        except (GameAssetError, InterruptedError):
            raise
        except (AttributeError, OSError, TypeError, ValueError, OverflowError) as error:
            raise GameAssetError('stream', 'PCK output write failed') from error
        if type(count) is not int or count != len(data) or type(after) is not int or after != position + len(data):
            _fail('stream', 'PCK output did not accept/advance by a complete block')
        return after

    def _digests(self, source, offset, count):
        weak, strong = md5(usedforsecurity=False), sha256()
        for block in self._blocks(source, offset, count):
            weak.update(block)
            strong.update(block)
        return weak.digest(), strong.digest()

    def _sha(self, source, offset, count):
        strong = sha256()
        for block in self._blocks(source, offset, count):
            strong.update(block)
        return strong.digest()

    def read_member(self, source, index, member_key, output, config):
        selector = _configuration(config)
        entry = self._metadata(source, selector)
        fact = self._selected(index, entry, member_key)
        self._output(source, output)
        expected_md5, expected_sha = self._digests(source, fact[2], fact[3])
        if expected_md5 != fact[4]:
            _fail('checksum', 'PCK selected native MD5 checksum does not match its stored bytes')
        weak, strong, position = md5(usedforsecurity=False), sha256(), 0
        for block in self._blocks(source, fact[2], fact[3]):
            weak.update(block)
            strong.update(block)
            position = self._write(output, block, position)
        if position != fact[3] or weak.digest() != expected_md5 or strong.digest() != expected_sha:
            _fail('source_changed', 'PCK selected source bytes changed during read')
        self._same_native(source, entry)

    def rebuild(self, source, index, replacements, output, config):
        selector = _configuration(config)
        captured = _items(replacements, MAX_PUBLIC, 'replacement')
        entry = self._metadata(source, selector)
        self._whole(index, entry)
        # Freeze all selected facts before any replacement/output callbacks.
        requested = tuple((self._position(entry, key), stream) for key, stream in captured)
        self._output(source, output)
        measured, changed = [], []
        final_size = entry[0][0]
        for position, stream in requested:
            fact = entry[4][position]
            if _aliases(stream, source) or _aliases(stream, output):
                _fail('stream', 'PCK replacement aliases source or output')
            replacement_size = _size(stream)
            if replacement_size > MAX_MEMBER:
                _fail('limit', 'PCK replacement exceeds256 MiB')
            native_md5, native_sha = self._digests(source, fact[2], fact[3])
            if native_md5 != fact[4]:
                _fail('checksum', 'PCK changed member original checksum is invalid')
            replacement_md5, replacement_sha = self._digests(stream, 0, replacement_size)
            measured.append((stream, replacement_size, replacement_md5, replacement_sha))
            if (replacement_size, replacement_sha) != (fact[3], native_sha):
                appended = (final_size + 15) // 16 * 16
                if appended + replacement_size > MAX_ARCHIVE:
                    _fail('limit', 'PCK appended output exceeds16 GiB')
                changed.append((fact, stream, replacement_size, replacement_md5, replacement_sha, appended))
                final_size = appended + replacement_size
        self._same_native(source, entry)
        source_sha = self._sha(source, 0, entry[0][0])
        prefix = bytearray(entry[0][2])
        for fact, stream, size, checksum, strong, appended in changed:
            struct.pack_into('<QQ', prefix, fact[5], appended - entry[2], size)
            prefix[fact[5] + 16:fact[5] + 32] = checksum
        # Prefix patches are fixed-width. Everything after the original base is
        # copied verbatim, retaining opaque records, old bodies, gaps and tails.
        position = 0
        for start in range(0, len(prefix), CHUNK):
            position = self._write(output, bytes(prefix[start:start + CHUNK]), position)
        copied = sha256(entry[0][2])
        for block in self._blocks(source, entry[2], entry[0][0] - entry[2]):
            copied.update(block)
            position = self._write(output, block, position)
        if copied.digest() != source_sha:
            _fail('source_changed', 'PCK original stored body changed during copying')
        for fact, stream, size, checksum, strong, appended in changed:
            if position < appended:
                position = self._write(output, bytes(appended - position), position)
            weak_actual, strong_actual = md5(usedforsecurity=False), sha256()
            for block in self._blocks(stream, 0, size):
                weak_actual.update(block)
                strong_actual.update(block)
                position = self._write(output, block, position)
            if weak_actual.digest() != checksum or strong_actual.digest() != strong or _size(stream) != size:
                _fail('source_changed', 'PCK replacement changed during append')
        for stream, size, checksum, strong in measured:
            if _size(stream) != size or self._digests(stream, 0, size) != (checksum, strong):
                _fail('source_changed', 'PCK replacement changed after capture')
        if position != final_size or self._sha(source, 0, entry[0][0]) != source_sha:
            _fail('source_changed', 'PCK source/output length or digest changed')
        self._same_native(source, entry)
