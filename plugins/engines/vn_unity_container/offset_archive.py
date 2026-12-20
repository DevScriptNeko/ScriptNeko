"""Plain embedded UnityFS sources with an immutable leading byte region.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from hashlib import sha256
from dataclasses import dataclass
from contextlib import contextmanager
from struct import unpack_from
from tempfile import SpooledTemporaryFile

from scriptneko.sdk import ArchiveIndex, GameAssetError

from .archive import _aliases, _size, _write
from .snapshot import same


@dataclass(frozen=True)
class OffsetSnapshot:
    size: int
    prefix: bytes
    native_size: int
    native: ArchiveIndex
    digest: bytes


class BoundedSlice:
    def __init__(self, source, offset, size):
        self.source, self.offset, self.size, self.position = source, offset, size, 0

    def tell(self):
        return self.position

    def seek(self, value, whence=0):
        if type(value) is not int or whence not in (0, 1, 2):
            raise GameAssetError('stream', 'Invalid embedded UnityFS seek')
        target = value + (self.position if whence == 1 else self.size if whence == 2 else 0)
        if target < 0:
            raise GameAssetError('stream', 'Negative embedded UnityFS seek')
        self.position = target
        return target

    def read(self, count=-1):
        if type(count) is not int:
            raise GameAssetError('stream', 'Invalid embedded UnityFS read')
        if count < 0:
            count = self.size - self.position
        count = min(count, max(0, self.size - self.position))
        self.source.seek(self.offset + self.position)
        data = self.source.read(count)
        self.position += len(data)
        return data


class OffsetArchive:
    api_version = 1
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1
    padding_alignment = 1
    max_size = 1024**3

    def __init__(self, leaf, leaf_config, cancellation=None):
        self.leaf = leaf
        self.leaf_config = dict(leaf_config)
        self.cancellation = cancellation

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    @classmethod
    def validate_config(cls, config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'offset'}
                or config['variant'] != cls.variant or type(config['offset']) is not int
                or not 0 <= config['offset'] <= 4096):
            raise GameAssetError('config', 'Select the exact embedded UnityFS variant and native offset')

    def inspect(self, source, config):
        self.validate_config(config)
        self.check()
        offset = config['offset']
        size = _size(source)
        if not offset + 40 <= size <= self.max_size:
            raise GameAssetError('bounds', 'Embedded UnityFS exceeds its source bounds')
        source.seek(0)
        head = source.read(offset + 160)
        native = head[offset:]
        if native[:8] != b'UnityFS\0':
            raise GameAssetError('signature', 'Embedded source does not contain the selected UnityFS header')
        end = native.find(b'\0', 12, 76)
        end = native.find(b'\0', end + 1, 140) if end >= 0 else -1
        if end < 0 or end + 21 > len(native):
            raise GameAssetError('bounds', 'Embedded UnityFS header strings are not bounded')
        length = unpack_from('>Q', native, end + 1)[0]
        padding = -(offset + length) % self.padding_alignment
        if length < 40 or offset + length + padding != size:
            raise GameAssetError('bounds', 'Embedded UnityFS length and native padding do not close at EOF')
        source.seek(offset + length)
        if source.read(padding) != bytes(padding):
            raise GameAssetError('variant', 'Embedded UnityFS padding must be zero')
        index = self.leaf.inspect(BoundedSlice(source, offset, length), self.leaf_config)
        digest = sha256()
        for position in range(0, size, 256 * 1024):
            self.check()
            source.seek(position)
            block = source.read(min(256 * 1024, size - position))
            if type(block) is not bytes or len(block) != min(256 * 1024, size - position):
                raise GameAssetError('stream', 'Embedded UnityFS source changed during hashing')
            digest.update(block)
        if _size(source) != size:
            raise GameAssetError('conflict', 'Embedded UnityFS source changed during inspection')
        self.check()
        return ArchiveIndex(self.codec_id, index.members,
                            OffsetSnapshot(size, head[:offset], length, index, digest.digest()))

    def current(self, source, index, config):
        fresh = self.inspect(source, config)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            raise GameAssetError('conflict', 'Embedded UnityFS source or offset snapshot changed')
        return fresh

    def read_member(self, source, index, member_key, output, config):
        fresh = self.current(source, index, config)
        if _aliases(source, output):
            raise GameAssetError('stream', 'Embedded UnityFS output aliases its original source')
        self.leaf.read_member(BoundedSlice(source, len(fresh.state.prefix), fresh.state.native_size),
                              fresh.state.native, member_key, output, self.leaf_config)
        self.current(source, index, config)

    def read_members(self, source, index, keys, open_output, config):
        fresh = self.current(source, index, config)
        if (type(keys) is not tuple or len(keys) > len(fresh.members)
                or any(type(key) is not str for key in keys) or len(keys) != len(set(keys))
                or set(keys) - {m.key for m in fresh.members} or not callable(open_output)):
            raise GameAssetError('key', 'Embedded UnityFS batch needs distinct bounded member keys')
        @contextmanager
        def guarded(key):
            with open_output(key) as stream:
                if _aliases(source, stream):
                    raise GameAssetError('stream', 'Embedded UnityFS batch output aliases its source')
                self.check()
                yield stream
        sliced = BoundedSlice(source, len(fresh.state.prefix), fresh.state.native_size)
        if getattr(self.leaf, 'batch_read_api_version', None) == 1:
            self.leaf.read_members(sliced, fresh.state.native, keys, guarded, self.leaf_config)
        else:
            for key in keys:
                with guarded(key) as output:
                    self.leaf.read_member(sliced, fresh.state.native, key, output, self.leaf_config)
        self.current(source, index, config)

    def rebuild(self, source, index, replacements, output, config):
        fresh = self.current(source, index, config)
        if _aliases(source, output) or _size(output):
            raise GameAssetError('stream', 'Embedded UnityFS rebuild needs an empty independent destination')
        if not isinstance(replacements, Mapping) or any(_aliases(source, s) or _aliases(output, s)
                                                        for s in replacements.values()):
            raise GameAssetError('stream', 'Embedded UnityFS replacements need independent streams')
        with SpooledTemporaryFile(max_size=8 * 1024**2) as temporary:
            self.leaf.rebuild(BoundedSlice(source, len(fresh.state.prefix), fresh.state.native_size),
                               fresh.state.native, replacements, temporary, self.leaf_config)
            self.current(source, index, config)
            # SDK destinations can be write-only. Validate the private native
            # result before emitting its unchanged physical prefix and padding.
            self.leaf.inspect(temporary, self.leaf_config)
            length = _size(temporary)
            padding = -(len(fresh.state.prefix) + length) % self.padding_alignment
            if len(fresh.state.prefix) + length + padding > self.max_size:
                raise GameAssetError('limit', 'Changed embedded UnityFS exceeds its source byte budget')
            _write(output, fresh.state.prefix)
            temporary.seek(0)
            while chunk := temporary.read(256 * 1024):
                self.check()
                _write(output, chunk)
            _write(output, bytes(padding))
        self.current(source, index, config)
