"""Explicit plain LUCA archive layout used by the local Windows LOOPERS edition.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from hashlib import sha256
from io import BytesIO
from struct import Struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember

from .archive import (LucaPakCodec, MAX_ARCHIVE, MAX_INDEX, MAX_MEMBER, MAX_MEMBERS,
                      _Entry, _Snapshot, _empty_output, _fail, _length, _write)
from .cz import HEADER_LENGTHS
from .checksum import XXH64

ID = 'vn_luca:loopers-pak'
HEADER = Struct('<8I2B')
U32 = Struct('<I')
PAIR = Struct('<2I')
DESCRIPTOR = Struct('<BBI')
TABLES = {(1, 2), (3, 1), (4, 2), (10, 8), (11, 8)}
TEXT_CONFIG = {'variant': 'loopers-clear-script-v1'}
IMAGE_CONFIG = {'variant': 'loopers-cz-stable-headers-v1'}
HASH_IMAGE_CONFIG = {'variant': 'luca-cz-xxh64-stable-headers-v1'}
PIXEL_TAGS = {b'CZ0\0', b'CZ1\0', b'CZ3\0', b'CZ4\0'}


class LoopersPak(LucaPakCodec):
    codec_id = ID
    version = '1.0.0'
    batch_read_api_version = 1

    @staticmethod
    def verify_prepared_movie_archive(source, candidate, checkpoint):
        from .loopers_movie_archive import verify_prepared_archive
        return verify_prepared_archive(source, candidate, checkpoint)

    @staticmethod
    def verify_lunaria_prepared_movie_archive(source, candidate, checkpoint):
        from .lunaria_movie_bank import verify_prepared_archive
        return verify_prepared_archive(source, candidate, checkpoint)

    @staticmethod
    def verify_referenced_lunaria_movie_archive(source, candidate, checkpoint, profile, verify_auxiliary):
        from .lunaria_movie_bank import verify_additional_prepared_archive
        return verify_additional_prepared_archive(source, candidate, checkpoint, profile, verify_auxiliary)

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) not in (TEXT_CONFIG, IMAGE_CONFIG, HASH_IMAGE_CONFIG):
            _fail('config', 'Select an explicit qualified plain LUCA PAK layout')

    def inspect(self, source, config):
        self.validate_config(config)
        image = dict(config) != TEXT_CONFIG
        hashed = dict(config) == HASH_IMAGE_CONFIG
        size = _length(source)
        if not 40 <= size <= MAX_ARCHIVE:
            _fail('limit', 'LOOPERS archive exceeds its native byte budget')
        header = self._read(source, 0, HEADER.size)
        data_at, count, base, block, subdir, a, b, c, descriptors, flags = HEADER.unpack(header)
        if (any((a, b, c)) or not 1 <= count <= MAX_MEMBERS or base + count > 65536
                or not 40 <= data_at <= min(size, MAX_INDEX)):
            _fail('variant', 'Unexpected LOOPERS PAK header')
        if image:
            if block != 2048 or flags not in (6, 7) or descriptors > 3 + hashed:
                _fail('variant', 'Unexpected LOOPERS PAK image metadata')
        elif (block, flags, descriptors, subdir) != (4, 6, 0, 0):
            _fail('variant', 'Unexpected LOOPERS PAK scenario metadata')
        metadata = self._read(source, 0, data_at)
        desc_end = HEADER.size + descriptors * DESCRIPTOR.size
        names_word = (desc_end + 3) & ~3
        table_at = names_word + 4
        directory_end = table_at + count * PAIR.size
        names_at = directory_end + (12 * count if flags == 7 else 0)
        if subdir:
            if subdir != names_at:
                _fail('bounds', 'LOOPERS PAK subdirectory is outside its declared location')
            label_end = metadata.find(b'\0', subdir, min(data_at, subdir + 32))
            label = metadata[subdir:label_end] if label_end > subdir else b''
            if not label.endswith(b'/') or not label[:-1].isalnum():
                _fail('variant', 'LOOPERS PAK has an unknown subdirectory label')
            names_at = label_end + 1
        if (names_at >= data_at or any(metadata[desc_end:names_word])
                or U32.unpack_from(metadata, names_word)[0] != names_at):
            _fail('bounds', 'LOOPERS archive names exceed their native metadata boundary')
        tables = sorted((DESCRIPTOR.unpack_from(metadata, HEADER.size + j * DESCRIPTOR.size)
                         for j in range(descriptors)), key=lambda item: item[2])
        names_end = tables[0][2] if tables else data_at
        limit, kinds, checksum_at, extra = names_end, set(), None, set()
        for kind, width, offset in tables:
            if ((kind, width) not in TABLES or kind in kinds or limit != offset
                    or not names_at < offset <= data_at - width * count):
                _fail('variant', 'Unknown or overlapping LOOPERS image descriptor')
            kinds.add(kind)
            limit = offset + width * count
            if kind in (10, 11):
                if checksum_at is not None:
                    _fail('variant', 'Multiple LUCA payload checksums are unsupported')
                checksum_at = offset
                continue
            for i in range(count):
                value = int.from_bytes(metadata[offset + width*i:offset + width*(i+1)], 'little')
                if ((kind == 1 and value and not base <= value < base + count)
                        or (kind == 3 and value not in (0, 2, 3))):
                    _fail('variant', 'Unknown LOOPERS image descriptor value')
                if kind == 4 and value:
                    extra.add(i)
        if (checksum_at is not None) != hashed or any(metadata[limit:]) or (data_at % block):
            _fail('variant', 'LOOPERS archive has unexpected metadata padding')
        raw_names = metadata[names_at:names_end].split(b'\0', count)
        if len(raw_names) != count + 1 or any(raw_names[-1]) or tables and raw_names[-1]:
            _fail('bounds', 'LOOPERS PAK names do not fill their qualified metadata region')
        members = []
        for i, name in enumerate(raw_names[:-1]):
            self._check()
            try:
                decoded = name.decode('utf8')
            except UnicodeDecodeError:
                _fail('variant', 'LOOPERS PAK name is not strict UTF-8')
            location, length = PAIR.unpack_from(metadata, table_at + i * PAIR.size)
            start = location * block
            if hashed and start == length == 0:
                if any(metadata[checksum_at + 8*i:checksum_at + 8*(i+1)]):
                    _fail('variant', 'Empty LUCA member has a nonzero checksum')
                entry = _Entry(0, 0, i, base + i)
                members.append(ArchiveMember(f'member-{i:06d}', 'opaque/' + decoded, 0, entry))
                continue
            if not 0 < length <= MAX_MEMBER or not data_at <= start <= size - length:
                _fail('bounds', 'LOOPERS PAK member exceeds its physical extent')
            if image:
                prefix = self._read(source, start, min(36, length))
                if len(prefix) >= 15 and prefix[:4] in PIXEL_TAGS and i not in extra:
                    native_header, = U32.unpack_from(prefix, 4)
                    depth = prefix[12:14]
                    if flags == 7:
                        fields = prefix[24:min(32, native_header)].ljust(12, b'\0')
                        if metadata[directory_end + 12*i:directory_end + 12*(i+1)] != fields:
                            _fail('variant', 'LOOPERS archive crop metadata differs from the texture header')
                    family = prefix[:3].decode('ascii').lower()
                    if native_header == 512 and family == 'cz0':
                        family += '-loopers-512'
                    elif depth == b'\xf8\0' and family in ('cz0', 'cz1'):
                        family += '-indexed8-tag248'
                    decoded = family + '/' + decoded
                else:
                    decoded = 'opaque/' + decoded
            entry = _Entry(start, length, i, base + i)
            members.append(ArchiveMember(f'member-{i:06d}', decoded, length, entry))
        by_offset = sorted((member.state.offset, member.state.offset + member.size)
                           for member in members if member.size)
        if any(left[1] > right[0] for left, right in zip(by_offset, by_offset[1:])):
            _fail('bounds', 'LOOPERS PAK member ranges overlap')
        members = tuple(members)
        state = _Snapshot(size, metadata, sha256(metadata).digest(), block, flags, False, members, table_at, checksum_at)
        return ArchiveIndex(ID, members, state)

    def read_members(self, source, index, keys, open_output, config):
        canonical = self._checked(source, index, config)
        if type(keys) is not tuple or len(keys) > len(index.members) or len(set(keys)) != len(keys):
            _fail('members', 'LOOPERS PAK needs known distinct member keys')
        for key in keys:
            member = canonical.member(key)
            with open_output(key) as output:
                _empty_output(source, output)
                if canonical.state.checksum_at is None:
                    for chunk in self._blocks(source, member.state.offset, member.size):
                        _write(output, chunk)
                else:
                    # The selected native checksum must pass before publishing the member.
                    data = self._read(source, member.state.offset, member.size)
                    self.verify_member(canonical, member, data)
                    for chunk in self._blocks(BytesIO(data), 0, len(data)):
                        _write(output, chunk)

    @staticmethod
    def verify_member(index, member, data):
        checksum = XXH64()
        checksum.update(data)
        LucaPakCodec._verify_checksum(index, member, checksum)

    def rebuild(self, source, index, replacements, output, config):
        canonical = self._checked(source, index, config)
        if dict(config) != TEXT_CONFIG:
            for key, replacement in replacements.items():
                member = canonical.member(key)
                if member.name.startswith('opaque/'):
                    _fail('read_only', 'Only qualified LOOPERS textures may be replaced')
                head = self._read(source, member.state.offset, 8)
                length, = U32.unpack_from(head, 4)
                if (length not in (*HEADER_LENGTHS, 512)
                        or self._read(source, member.state.offset, length) != self._read(replacement, 0, length)):
                    _fail('variant', 'LOOPERS edits must retain the original texture header and crop data')
        super().rebuild(source, index, replacements, output, config)
