"""Independent ordinal Filename/Pack transport; native names remain byte-exact.

This explicit variant distinguishes colliding safe native names by physical
record ordinal. It does not deduplicate names or interpret member payloads.
See SDAT_ORDINAL_PLAN.md for source facts and the pre-implementation contract.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct
import unicodedata

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .archive import (
    CHUNK, MAX_ARCHIVE, MAX_FILES, MAX_INDEX, MAX_MEMBER, SteamSDATCodec,
    _aliases, _fail, _length,
)

VARIANT = 'steam-filename-pack-ordinal-v1'


@dataclass(frozen=True)
class _Entry:
    offset: int
    size: int
    fields_at: int
    native_name: bytes
    portable_name: str


@dataclass(frozen=True)
class _Snapshot:
    size: int
    metadata: bytes
    entries: tuple


def _entry_values(entry):
    if (type(entry) is not _Entry
            or any(type(v) is not int for v in (entry.offset, entry.size, entry.fields_at))
            or type(entry.native_name) is not bytes or type(entry.portable_name) is not str):
        _fail('index', 'Ordinal SDAT entry requires its exact typed native state')
    return (entry.offset, entry.size, entry.fields_at, entry.native_name, entry.portable_name)


def _index_values(index):
    """Capture public contract values and our own opaque state before callbacks."""
    if (type(index) is not ArchiveIndex or type(index.codec_id) is not str
            or type(index.api_version) is not int or index.api_version != 1
            or type(index.members) is not tuple or len(index.members) > MAX_FILES
            or type(index.state) is not _Snapshot):
        _fail('index', 'Ordinal SDAT requires its inspected native index')
    state = index.state
    if (type(state.size) is not int or not 48 <= state.size <= MAX_ARCHIVE
            or type(state.metadata) is not bytes
            or not 48 <= len(state.metadata) <= min(state.size, MAX_INDEX)
            or type(state.entries) is not tuple or len(state.entries) != len(index.members)):
        _fail('index', 'Ordinal SDAT recorded metadata extent is invalid')
    entries = tuple(_entry_values(entry) for entry in state.entries)
    members = []
    for member in index.members:
        if (type(member) is not ArchiveMember or type(member.key) is not str
                or type(member.name) is not str or type(member.size) is not int):
            _fail('index', 'Ordinal SDAT member no longer matches its snapshot')
        members.append((member.key, member.name, member.size, _entry_values(member.state)))
    return (index.codec_id, index.api_version, state.size, state.metadata, entries, tuple(members))


class OrdinalSteamSDATCodec(SteamSDATCodec):
    """Reuse only our existing bounded binary stream helpers, not old parsing."""

    api_version = 1
    codec_id = 'vn_aquaplus_container:sdat-ordinal'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            _fail('config', 'Ordinal SDAT requires steam-filename-pack-ordinal-v1')

    @classmethod
    def _config(cls, config):
        cls.validate_config(config)
        return {'variant': VARIANT}

    def _blocks(self, source, offset, length):
        """An observer may move either cursor; every read owns its position."""
        try:
            while length:
                self._check()
                source.seek(offset)
                requested = min(CHUNK, length)
                block = source.read(requested)
                if type(block) is not bytes or not 0 < len(block) <= requested:
                    _fail('truncated', 'Ordinal SDAT source violates bounded binary reads')
                offset += len(block)
                length -= len(block)
                yield block
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'Ordinal SDAT binary source cannot be read') from error

    @staticmethod
    def _emit(output, block, position):
        """Own the output position, allowing observer-only cursor movement."""
        try:
            if _length(output) != position:
                _fail('conflict', 'Ordinal SDAT output length changed outside this operation')
            output.seek(position)
            if output.tell() != position:
                _fail('stream', 'Ordinal SDAT output cannot seek to its owned position')
            written = output.write(block)
            ending = position + len(block)
            if (type(written) is not int or written != len(block)
                    or output.tell() != ending or _length(output) != ending):
                _fail('stream', 'Ordinal SDAT output rejected a complete positioned block')
            return ending
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'Ordinal SDAT requires seekable binary output') from error

    def _fresh_output(self, output):
        try:
            if _length(output) != 0:
                _fail('stream', 'Ordinal SDAT output must be a fresh empty stream')
            # Cancellation may move an otherwise empty stream's cursor. Own it
            # without invoking write callbacks before the selection is frozen.
            output.seek(0)
            if output.tell() != 0:
                _fail('stream', 'Ordinal SDAT output cannot seek to its beginning')
        except (AttributeError, OSError, TypeError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('stream', 'Ordinal SDAT requires seekable empty output') from error

    def inspect(self, source, config):
        self._config(config)
        self._check()
        size = _length(source)
        if not 48 <= size <= MAX_ARCHIVE:
            _fail('limit', 'Ordinal SDAT length is outside supported bounds')
        header = self._read(source, 0, 20)
        if header[:12] != b'Filename    ':
            _fail('variant', 'Ordinal SDAT requires the readable Steam Filename section')
        names_length, first_name = struct.unpack_from('<II', header, 12)
        if not 20 <= names_length <= min(size, MAX_INDEX):
            _fail('bounds', 'Ordinal SDAT name section length is invalid')
        if first_name < 4 or first_name % 4 or first_name > names_length - 16:
            _fail('index', 'Ordinal SDAT first name does not bound an offset table')
        count = first_name // 4
        if count > MAX_FILES:
            _fail('limit', 'Ordinal SDAT exceeds its file-count budget')
        pack_start = (names_length + 7) & ~7
        if pack_start + 20 > min(size, MAX_INDEX):
            _fail('bounds', 'Ordinal SDAT Pack section lies outside metadata bounds')
        pack = self._read(source, pack_start, 20)
        if pack[:12] != b'Pack        ':
            _fail('variant', 'Ordinal SDAT requires the readable Steam Pack section')
        pack_length, pack_count = struct.unpack_from('<II', pack, 12)
        if pack_count != count or pack_length < 20 + count * 8:
            _fail('index', 'Ordinal SDAT section counts or Pack length disagree')
        metadata_end = (pack_start + pack_length + 7) & ~7
        if metadata_end > min(size, MAX_INDEX):
            _fail('limit', 'Ordinal SDAT metadata exceeds its bounds or 32 MiB budget')
        metadata = self._read(source, 0, metadata_end)
        if metadata[:20] != header or metadata[pack_start:pack_start + 20] != pack:
            _fail('conflict', 'Ordinal SDAT section headers changed during inspection')
        members, entries, ranges = [], [], []
        for ordinal in range(count):
            self._check()
            relative = struct.unpack_from('<I', metadata, 16 + ordinal * 4)[0]
            if not first_name <= relative < names_length - 16:
                _fail('bounds', 'Ordinal SDAT name points outside its name data')
            name_at = 16 + relative
            nul = metadata.find(b'\0', name_at, names_length)
            if nul < 0 or nul - name_at > 4096:
                _fail('name', 'Ordinal SDAT name is unterminated or exceeds its byte budget')
            native_name = metadata[name_at:nul]
            try:
                portable = native_name.decode('utf-8', errors='strict')
            except UnicodeError as error:
                raise GameAssetError('name', 'Ordinal SDAT requires strict UTF-8 names') from error
            if portable.startswith('\\'):
                portable = portable[1:]
            portable = portable.replace('\\', '/')
            fields_at = pack_start + 20 + ordinal * 8
            offset, length = struct.unpack_from('<II', metadata, fields_at)
            if length > MAX_MEMBER:
                _fail('limit', 'Ordinal SDAT member exceeds 256 MiB')
            if offset < metadata_end or offset > size or length > size - offset:
                _fail('bounds', 'Ordinal SDAT member overlaps metadata or exceeds source')
            key = f'member-{ordinal:06d}'
            # Validate native name BEFORE a prefix could conceal an absolute path
            # or device name. The first object is transient and never exported.
            ArchiveMember(key, portable, length)
            portable = unicodedata.normalize('NFC', portable)
            ArchiveMember(key, portable, length)
            entry = _Entry(offset, length, fields_at, native_name, portable)
            members.append(ArchiveMember(key, f'records/{ordinal:06d}/{portable}', length, entry))
            entries.append(entry)
            if length:
                ranges.append((offset, offset + length))
        ending = metadata_end
        for start, next_end in sorted(ranges):
            if start < ending:
                _fail('overlap', 'Ordinal SDAT overlapping or aliased payloads are unsupported')
            ending = next_end
        if (_length(source) != size or self._read(source, 0, len(metadata)) != metadata
                or _length(source) != size):
            _fail('conflict', 'Ordinal SDAT source metadata or length changed during inspection')
        return ArchiveIndex(self.codec_id, tuple(members), _Snapshot(size, metadata, tuple(entries)))

    def metadata_summary(self, source, config):
        index = self.inspect(source, config)
        extensions = Counter(m.name.rsplit('.', 1)[-1].lower() if '.' in m.name else '<none>'
                             for m in index.members)
        names = Counter(entry.portable_name.casefold() for entry in index.state.entries)
        return {'variant': VARIANT, 'member_count': len(index.members),
                'metadata_bytes': len(index.state.metadata), 'archive_bytes': index.state.size,
                'member_bytes': sum(m.size for m in index.members),
                'extension_counts': dict(sorted(extensions.items())),
                'colliding_name_groups': sum(count > 1 for count in names.values()),
                'ordinal_member_names': True, 'payload_read': False, 'inner_formats_decoded': 0}

    def _checked(self, source, index, config):
        owned_config = self._config(config)
        captured = _index_values(index)
        if captured[0] != self.codec_id:
            _fail('index', 'Ordinal SDAT index belongs to a different codec')
        self._check()
        if (_length(source) != captured[2]
                or self._read(source, 0, len(captured[3])) != captured[3]):
            _fail('conflict', 'Ordinal SDAT source metadata changed after inspection')
        canonical = self.inspect(source, owned_config)
        if captured != _index_values(canonical):
            _fail('index', 'Ordinal SDAT derived state differs from canonical native sections')
        return canonical

    def read_member(self, source, index, member_key, output, config):
        owned_config = self._config(config)
        if type(member_key) is not str:
            _fail('unknown_member', 'Ordinal SDAT requires a textual member key')
        canonical = self._checked(source, index, owned_config)
        member = canonical.member(member_key)
        if _aliases(source, output):
            _fail('stream', 'Ordinal SDAT source and output must be separate')
        self._fresh_output(output)
        position = 0
        for block in self._blocks(source, member.state.offset, member.size):
            position = self._emit(output, block, position)
        self._checked(source, canonical, owned_config)
        self._emit(output, b'', position)

    def rebuild(self, source, index, replacements, output, config):
        owned_config = self._config(config)
        if not isinstance(replacements, Mapping):
            _fail('stream', 'Ordinal SDAT needs a replacement mapping')
        # Snapshot the selection before cancellation/stream callbacks can mutate
        # the caller's mapping. Streams remain host-owned and are hashed twice.
        if len(replacements) > MAX_FILES:
            _fail('limit', 'Ordinal SDAT has too many replacements')
        selected = []
        for item in replacements.items():
            if len(selected) >= MAX_FILES:
                _fail('limit', 'Ordinal SDAT has too many replacements')
            try:
                key, stream = item
            except (TypeError, ValueError) as error:
                raise GameAssetError('stream', 'Ordinal SDAT replacement entries require key/stream pairs') from error
            selected.append((key, stream))
        selected = tuple(selected)
        keys = [key for key, _ in selected]
        if any(type(key) is not str for key in keys) or len(set(keys)) != len(keys):
            _fail('unknown_member', 'Ordinal SDAT replacement keys must be unique text')
        canonical = self._checked(source, index, owned_config)
        if _aliases(source, output):
            _fail('stream', 'Ordinal SDAT source and output must be separate')
        self._fresh_output(output)
        changed = {}
        planned = []
        for key, stream in selected:
            member = canonical.member(key)
            if _aliases(source, stream) or _aliases(output, stream):
                _fail('stream', 'Ordinal SDAT replacement streams must be separate')
            length = _length(stream)
            if length > MAX_MEMBER:
                _fail('limit', 'Ordinal SDAT replacement exceeds 256 MiB')
            digest, position, equal = sha256(), 0, length == member.size
            for block in self._blocks(stream, 0, length):
                digest.update(block)
                if equal and self._read(source, member.state.offset + position, len(block)) != block:
                    equal = False
                position += len(block)
            planned.append((stream, length))
            if not equal:
                changed[key] = (stream, length, digest.digest())
        state = canonical.state
        metadata, ending = bytearray(state.metadata), state.size
        for member in canonical.members:
            if member.key in changed:
                length = changed[member.key][1]
                if ending > 0xffffffff:
                    _fail('limit', 'Ordinal SDAT appended offset exceeds uint32')
                struct.pack_into('<II', metadata, member.state.fields_at, ending, length)
                ending += length
        if ending > MAX_ARCHIVE:
            _fail('limit', 'Ordinal SDAT rebuild exceeds 16 GiB')
        # No bytes have been written yet. Revalidate the source after planning
        # callbacks, then sizes of ALL replacements, including equal no-ops.
        self._checked(source, canonical, owned_config)
        if any(_length(stream) != length for stream, length in planned):
            _fail('conflict', 'Ordinal SDAT replacement length changed during planning')
        position = self._emit(output, bytes(metadata), 0)
        for block in self._blocks(source, len(metadata), state.size - len(metadata)):
            position = self._emit(output, block, position)
        for member in canonical.members:
            if member.key in changed:
                stream, length, expected = changed[member.key]
                actual = sha256()
                for block in self._blocks(stream, 0, length):
                    actual.update(block)
                    position = self._emit(output, block, position)
                if actual.digest() != expected or _length(stream) != length:
                    _fail('conflict', 'Ordinal SDAT replacement changed during rebuild')
        self._checked(source, canonical, owned_config)
        self._emit(output, b'', position)
