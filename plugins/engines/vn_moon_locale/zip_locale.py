"""To the Moon's ordinary, unencrypted localization ZIP container.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from contextlib import contextmanager
from copy import copy
from hashlib import sha256
from io import BytesIO
import os
import stat
from zipfile import BadZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

ID = 'vn_moon_locale:language-zip'
VARIANT = 'moon-lang-zip-v1'
MAX_SOURCE = 64 * 1024 * 1024
MAX_EXPANDED = 128 * 1024 * 1024
MAX_MEMBER = 16 * 1024 * 1024
MAX_MEMBERS = 2048
CHUNK = 1024 * 1024


def fail(code, text):
    raise GameAssetError(code, text)


def alias(left, right):
    if left is right:
        return True
    try:
        return os.path.samestat(os.fstat(left.fileno()), os.fstat(right.fileno()))
    except (AttributeError, OSError, ValueError):
        return False


def bounded_bytes(stream, maximum):
    stream.seek(0, 2)
    size = stream.tell()
    if type(size) is not int or not 0 <= size <= maximum:
        fail('limit', 'Localization stream exceeds its byte budget')
    stream.seek(0)
    chunks = []
    for offset in range(0, size, CHUNK):
        amount = min(size - offset, CHUNK)
        data = stream.read(amount)
        if type(data) is not bytes or len(data) != amount:
            fail('stream', 'Localization stream size changed')
        chunks.append(data)
    if stream.read(1):
        fail('stream', 'Localization stream size changed')
    return b''.join(chunks)


def emit(stream, data):
    if stream.seek(0, 2) != 0:
        fail('stream', 'Localization output must start empty')
    for offset in range(0, len(data), CHUNK):
        part = data[offset:offset + CHUNK]
        if stream.write(part) != len(part) or stream.tell() != offset + len(part):
            fail('stream', 'Localization output was not written completely')


@contextmanager
def archive(raw):
    if not raw.startswith(b'PK\x03\x04'):
        fail('variant', 'Expected an ordinary unencrypted localization ZIP')
    try:
        with ZipFile(BytesIO(raw)) as file:
            entries = file.infolist()
            if not 1 <= len(entries) <= MAX_MEMBERS:
                fail('limit', 'Localization ZIP exceeds its member budget')
            if sum(info.file_size for info in entries) > MAX_EXPANDED:
                fail('limit', 'Localization ZIP exceeds its expansion budget')
            names = set()
            for info in entries:
                mode = info.external_attr >> 16
                name = info.filename.rstrip('/')
                if (info.orig_filename != info.filename or not info.filename.startswith('lang/')
                        or '\\' in name or ':' in name or any(p in ('', '.', '..') for p in name.split('/'))
                        or name.casefold() in names or stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)
                        or info.flag_bits & ~0x800 or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                        or not 0 <= info.file_size <= MAX_MEMBER
                        or (info.is_dir() and info.file_size)):
                    fail('variant', 'Unknown or unsafe localization ZIP entry')
                names.add(name.casefold())
            yield file, entries
    except (BadZipFile, NotImplementedError, RuntimeError) as error:
        raise GameAssetError('zip', 'Invalid localization ZIP structure or checksum') from error


def body(file, info):
    with file.open(info) as stream:
        raw = stream.read(info.file_size + 1)
    if len(raw) != info.file_size:
        fail('zip', 'Localization ZIP member size differs from its index')
    return raw


class MoonLocaleZip:
    api_version = 1
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit localization ZIP variant')

    def index(self, raw):
        with archive(raw) as (_, entries):
            members = tuple(ArchiveMember(f'member-{i:06d}', info.filename, info.file_size)
                            for i, info in enumerate(entries) if not info.is_dir())
        return ArchiveIndex(ID, members, sha256(raw).digest())

    def inspect(self, source, config):
        self.validate_config(config)
        return self.index(bounded_bytes(source, MAX_SOURCE))

    def checked(self, source, index, config):
        self.validate_config(config)
        raw = bounded_bytes(source, MAX_SOURCE)
        fresh = self.index(raw)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            fail('conflict', 'Localization ZIP differs from its original inspection')
        return raw, fresh

    def read_member(self, source, index, key, output, config):
        @contextmanager
        def open_output(_key):
            yield output
        self.read_members(source, index, (key,), open_output, config)

    def read_members(self, source, index, keys, open_output, config):
        raw, fresh = self.checked(source, index, config)
        if type(keys) is not tuple or len(keys) > MAX_MEMBERS or any(type(k) is not str for k in keys) or len(set(keys)) != len(keys):
            fail('contract', 'Expected bounded unique localization member keys')
        with archive(raw) as (file, _):
            for key in keys:
                member = fresh.member(key)
                payload = body(file, file.getinfo(member.name))
                with open_output(key) as target:
                    if alias(source, target):
                        fail('stream', 'Localization output aliases the original source')
                    emit(target, payload)
        if bounded_bytes(source, MAX_SOURCE) != raw:
            fail('conflict', 'Localization ZIP changed during member reads')

    def rebuild(self, source, index, replacements, output, config):
        raw, fresh = self.checked(source, index, config)
        if alias(source, output) or not isinstance(replacements, Mapping):
            fail('stream', 'Localization rebuild requires distinct output and replacement streams')
        changes = {}
        total = 0
        for key, stream in replacements.items():
            if type(key) is not str or len(changes) >= MAX_MEMBERS or alias(source, stream) or alias(output, stream):
                fail('stream', 'Invalid localization replacement or alias')
            member = fresh.member(key)
            data = bounded_bytes(stream, MAX_MEMBER)
            total += len(data)
            if total > MAX_EXPANDED or member.name in changes:
                fail('limit', 'Localization replacements exceed their aggregate budget')
            changes[member.name] = data
        if changes:
            with archive(raw) as (file, _):
                changes = {name: data for name, data in changes.items() if data != body(file, file.getinfo(name))}
        if not changes:
            if bounded_bytes(source, MAX_SOURCE) != raw:
                fail('conflict', 'Localization ZIP changed during rebuild')
            emit(output, raw)
            return
        expected = {}
        with archive(raw) as (file, entries):
            staged = BytesIO()
            with ZipFile(staged, mode='w', allowZip64=False) as rebuilt:
                rebuilt.comment = file.comment
                for info in entries:
                    payload = changes.get(info.filename)
                    if payload is None:
                        payload = body(file, info)
                    expected[info.filename] = sha256(payload).digest()
                    rebuilt.writestr(copy(info), payload)
            result = staged.getvalue()
        if len(result) > MAX_SOURCE or bounded_bytes(source, MAX_SOURCE) != raw:
            fail('conflict', 'Localization export exceeds its budget or source changed')
        with archive(result) as (file, entries):
            if {info.filename: sha256(body(file, info)).digest() for info in entries} != expected:
                fail('integrity', 'Localization ZIP rebuild changed selected or opaque member bytes')
        emit(output, result)
