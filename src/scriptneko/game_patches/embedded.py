"""Bounded patch members embedded before the frozen runtime's CArchive.

The PyInstaller archive and its final cookie stay byte-for-byte intact.  Nothing
is extracted: all readers receive a seekable slice of a pinned executable.
"""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import shutil
import struct

from scriptneko.game_library.paths import open_readonly, GameLibraryPathError
from scriptneko.game_application.native import MAX_FILES, MAX_JSON
from .delta import CHUNK, MAX_BYTES
from .errors import PatchError


COOKIE = struct.Struct('!8sIIII64s')
COOKIE_MAGIC = b'MEI\014\013\012\013\016'
FOOTER = struct.Struct('<16sQQ32s')
MAGIC = b'SNEMBEDPATCHv1\0\0'
MAX_INDEX = 8 * 1024**2
MAX_MANIFEST = MAX_JSON
MAX_BANNER = 2 * 1024**2
MAX_ICON = 512 * 1024
MAX_RUNTIME = 256 * 1024**2
MAX_PAYLOAD = MAX_BYTES + MAX_MANIFEST
MAX_DATA = MAX_PAYLOAD + MAX_MANIFEST + MAX_BANNER + MAX_ICON
MAX_EXE = MAX_RUNTIME + MAX_DATA + MAX_INDEX + FOOTER.size
MAX_ENTRIES = MAX_FILES + 3


def _require(condition, code='invalid_package'):
    if not condition:
        raise PatchError(code)


def _json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            _require(key not in result)
            result[key] = value
        return result
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: _require(False))
    except (ValueError, UnicodeError, RecursionError) as error:
        raise PatchError('invalid_package') from error


def _name_limit(name):
    _require(type(name) is str)
    if name == 'patch.json':
        return MAX_MANIFEST
    if name == 'assets/banner.png':
        return MAX_BANNER
    if name == 'assets/icon.png':
        return MAX_ICON
    match = re.fullmatch(r'(?:payload/([0-9]{4})\.snd|extras/([0-9]{4})\.bin)', name)
    _require(match is not None)
    _require(int(match.group(1) or match.group(2)) < MAX_FILES)
    return MAX_PAYLOAD


def _archive_start(stream, *, maximum=MAX_EXE):
    size = os.fstat(stream.fileno()).st_size
    _require(COOKIE.size < size <= maximum)
    stream.seek(0)
    _require(stream.read(2) == b'MZ')
    stream.seek(size - COOKIE.size)
    raw = stream.read(COOKIE.size)
    _require(len(raw) == COOKIE.size)
    magic, length, toc_offset, toc_size, pyvers, pylib = COOKIE.unpack(raw)
    _require(magic == COOKIE_MAGIC and COOKIE.size <= length < size
             and 0 < toc_size <= length - COOKIE.size
             and 0 <= toc_offset <= length - COOKIE.size - toc_size
             and 0 < pyvers <= 99999 and b'\0' in pylib and bool(pylib.split(b'\0', 1)[0]))
    return size - length, size


def _read_index(stream):
    archive_start, file_size = _archive_start(stream)
    _require(archive_start >= FOOTER.size + 2)
    stream.seek(archive_start - FOOTER.size)
    footer = stream.read(FOOTER.size)
    _require(len(footer) == FOOTER.size)
    magic, index_size, container_size, digest = FOOTER.unpack(footer)
    _require(magic == MAGIC and 0 < index_size <= MAX_INDEX
             and index_size + FOOTER.size <= container_size <= MAX_DATA + MAX_INDEX + FOOTER.size
             and container_size <= archive_start - 2)
    start = archive_start - container_size
    _require(start + file_size - archive_start <= MAX_RUNTIME)
    index_start = archive_start - FOOTER.size - index_size
    stream.seek(index_start)
    raw = stream.read(index_size)
    _require(len(raw) == index_size and sha256(raw).digest() == digest)
    value = _json(raw)
    _require(type(value) is dict and set(value) == {'schema_version', 'entries'}
             and type(value['schema_version']) is int and value['schema_version'] == 1
             and type(value['entries']) is list and 1 <= len(value['entries']) <= MAX_ENTRIES)
    result, position, payload_size = {}, 0, 0
    paths = []
    for entry in value['entries']:
        _require(type(entry) is dict and set(entry) == {'path', 'offset', 'size', 'sha256'})
        limit = _name_limit(entry['path'])
        _require(type(entry['offset']) is int and entry['offset'] == position
                 and type(entry['size']) is int and 0 <= entry['size'] <= limit
                 and type(entry['sha256']) is str and re.fullmatch('[a-f0-9]{64}', entry['sha256']) is not None
                 and entry['path'] not in result)
        result[entry['path']] = dict(entry, absolute_offset=start + position)
        paths.append(entry['path'])
        position += entry['size']
        if entry['path'].startswith(('payload/', 'extras/')):
            payload_size += entry['size']
        _require(position <= MAX_DATA and payload_size <= MAX_PAYLOAD)
    _require(paths == sorted(paths) and 'patch.json' in result and start + position == index_start)
    return result


class BoundedStream(io.RawIOBase):
    """A slice with independent relative positions and no access to neighbours."""
    def __init__(self, stream, start, size, checkpoint=None):
        super().__init__()
        self._stream, self._start, self._size = stream, start, size
        self._position, self._checkpoint = 0, checkpoint

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        self._checkClosed()
        return self._position

    def seek(self, offset, whence=io.SEEK_SET):
        self._checkClosed()
        _require(type(offset) is int and whence in (io.SEEK_SET, io.SEEK_CUR, io.SEEK_END))
        position = offset + (0 if whence == io.SEEK_SET else self._position if whence == io.SEEK_CUR else self._size)
        _require(0 <= position <= self._size)
        self._position = position
        return position

    def read(self, size=-1):
        self._checkClosed()
        _require(type(size) is int and size >= -1)
        if self._checkpoint:
            self._checkpoint()
        remaining = self._size - self._position
        # Large members must always be consumed with explicit bounded reads.
        _require(size >= 0 or remaining <= MAX_INDEX)
        count = min(remaining, size if size >= 0 else remaining)
        _require(count <= MAX_INDEX)
        self._stream.seek(self._start + self._position)
        raw = self._stream.read(count)
        _require(len(raw) == count, 'payload_changed')
        self._position += len(raw)
        return raw

    def readinto(self, buffer):
        raw = self.read(min(len(buffer), CHUNK))
        buffer[:len(raw)] = raw
        return len(raw)


@contextmanager
def open_member(executable, relative, expected=None, *, checkpoint=None):
    """Open a member while the executable and its parent chain remain pinned."""
    path = Path(executable).absolute()
    try:
        with open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True) as stream:
            entries = _read_index(stream)
            _require(relative in entries)
            entry = entries[relative]
            if expected and {'size', 'sha256'} <= set(expected):
                _require(all(entry[key] == expected[key] for key in ('size', 'sha256')), 'payload_changed')
            member = BoundedStream(stream, entry['absolute_offset'], entry['size'], checkpoint)
            try:
                yield member
            finally:
                member.close()
    except (OSError, GameLibraryPathError, ValueError, TypeError, struct.error) as error:
        if isinstance(error, PatchError):
            raise
        raise PatchError('invalid_package') from error


def inspect_executable(executable):
    """Return the bounded index (not member contents) from a pinned executable."""
    path = Path(executable).absolute()
    try:
        with open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True) as stream:
            return {name: {key: entry[key] for key in ('size', 'sha256')} for name, entry in _read_index(stream).items()}
    except (OSError, GameLibraryPathError, ValueError, TypeError, struct.error) as error:
        if isinstance(error, PatchError):
            raise
        raise PatchError('invalid_package') from error


def write_executable(runtime, entries, destination, *, expected_runtime=None, checkpoint=None, progress=None,
                     icon_images=None):
    """Stream a fresh self-contained EXE, never overwriting an existing file.

    ``expected_runtime`` binds the common trusted runtime to its verified build
    receipt. The index records evidence of the exact bytes copied, not stat data.
    ``progress(done, total)`` reports copied bytes (total is initially unknown);
    cancellation and the free-space reserve are checked every chunk.
    """
    _require(hasattr(entries, 'items') and 1 <= len(entries) <= MAX_ENTRIES and 'patch.json' in entries)
    ordered = sorted(entries)
    for name in ordered:
        _name_limit(name)
    runtime, destination = Path(runtime).absolute(), Path(destination).absolute()
    created = False
    try:
        with open_readonly(runtime.parent, runtime.name, prevent_changes=True, writable_parents=True) as source:
            archive_start, runtime_size = _archive_start(source, maximum=MAX_RUNTIME)
            digest, runtime_digest, written = sha256(), sha256(), 0
            with destination.open('xb') as target:
                created = True
                def write(raw):
                    nonlocal written
                    _require(written + len(raw) <= MAX_EXE, 'limit')
                    _require(shutil.disk_usage(destination.parent).free >= 128 * 1024**2 + len(raw), 'disk_space')
                    _require(target.write(raw) == len(raw), 'filesystem_error')
                    digest.update(raw)
                    written += len(raw)
                    if progress:
                        progress(written, None)

                def copy(stream, size, *, runtime_part=False):
                    item_digest, received = sha256(), 0
                    while received < size:
                        if checkpoint:
                            checkpoint()
                        raw = stream.read(min(CHUNK, size - received))
                        _require(bool(raw), 'payload_changed')
                        received += len(raw)
                        _require(received <= size)
                        write(raw)
                        item_digest.update(raw)
                        if runtime_part:
                            runtime_digest.update(raw)
                    return {'size': received, 'sha256': item_digest.hexdigest()}

                source.seek(0)
                if icon_images is None:
                    copy(source, archive_start, runtime_part=True)
                else:
                    from .pe_icon import customize_prefix, MAX_PREFIX
                    _require(archive_start <= MAX_PREFIX, 'icon_runtime_unsupported')
                    prefix = source.read(archive_start)
                    _require(len(prefix) == archive_start, 'runtime_changed')
                    runtime_digest.update(prefix)
                    write(customize_prefix(prefix, icon_images))
                data_size, payload_size, index_entries = 0, 0, []
                for name in ordered:
                    if checkpoint:
                        checkpoint()
                    path = Path(entries[name]).absolute()
                    with open_readonly(path.parent, path.name, prevent_changes=True, writable_parents=True) as member:
                        size = os.fstat(member.fileno()).st_size
                        _require(0 <= size <= _name_limit(name))
                        data_size += size
                        if name.startswith(('payload/', 'extras/')):
                            payload_size += size
                        _require(data_size <= MAX_DATA and payload_size <= MAX_PAYLOAD)
                        evidence = copy(member, size)
                        _require(not member.read(1), 'payload_changed')
                        index_entries.append({'path': name, 'offset': data_size - size, **evidence})
                index = json.dumps({'schema_version': 1, 'entries': index_entries}, ensure_ascii=False,
                                   sort_keys=True, allow_nan=False, separators=(',', ':')).encode('utf-8')
                _require(0 < len(index) <= MAX_INDEX)
                footer = FOOTER.pack(MAGIC, len(index), data_size + len(index) + FOOTER.size, sha256(index).digest())
                write(index)
                write(footer)
                source.seek(archive_start)
                copy(source, runtime_size - archive_start, runtime_part=True)
                _require(not source.read(1), 'payload_changed')
                if expected_runtime is not None:
                    _require(expected_runtime == {'size': runtime_size, 'sha256': runtime_digest.hexdigest()}, 'runtime_changed')
                _require(written <= MAX_EXE)
                target.flush()
                os.fsync(target.fileno())
                if checkpoint:
                    checkpoint()
            return {'size': written, 'sha256': digest.hexdigest()}
    except BaseException:
        if created:
            destination.unlink(missing_ok=True)
        raise
