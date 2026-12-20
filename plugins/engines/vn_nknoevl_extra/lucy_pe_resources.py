# SPDX-License-Identifier: GPL-3.0-only
"""Bounded static PE32 transport for RT_ICON/RT_CURSOR component resources."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

VARIANT = 'pe32-icon-cursor-components-v1'
MAX_BYTES = 16 * 1024 * 1024

def read_all(source):
    at = source.tell()
    source.seek(0)
    parts = []
    total = 0
    while True:
        block = source.read(1024 * 1024)
        if not block: break
        parts.append(block)
        total += len(block)
        if total > MAX_BYTES: fail('limit', 'PE input exceeds 16 MiB')
    source.seek(at)
    return b''.join(parts)

def fail(code, message):
    raise GameAssetError(code, message)

def u16(data, off):
    if off < 0 or off + 2 > len(data): fail('bounds', 'PE field outside input')
    return struct.unpack_from('<H', data, off)[0]

def u32(data, off):
    if off < 0 or off + 4 > len(data): fail('bounds', 'PE field outside input')
    return struct.unpack_from('<I', data, off)[0]

def checksum(data, field):
    total = 0
    for pos in range(0, len(data), 2):
        if field <= pos < field + 4:
            continue
        total += data[pos] | ((data[pos + 1] if pos + 1 < len(data) else 0) << 8)
        total = (total & 0xffff) + (total >> 16)
    total = (total & 0xffff) + (total >> 16)
    return ((total & 0xffff) + len(data)) & 0xffffffff

@dataclass(frozen=True)
class State:
    digest: bytes
    size: int
    checksum_field: int
    code_offset: int
    code_size: int
    members: tuple

class PEPictureArchive:
    api_version = 1
    codec_id = 'vn_nknoevl_extra:pe-pictures'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Expected exact static PE32 image resource variant')

    def parse(self, data):
        if not 512 <= len(data) <= MAX_BYTES or data[:2] != b'MZ':
            fail('variant', 'Expected bounded PE32 image source')
        pe = u32(data, 0x3c)
        if data[pe:pe + 4] != b'PE\0\0': fail('variant', 'PE signature differs')
        coff = pe + 4
        count = u16(data, coff + 2)
        optional = coff + 20
        optional_size = u16(data, coff + 16)
        if u16(data, optional) != 0x10b or not 1 <= count <= 96 or optional_size < 128:
            fail('variant', 'Expected PE32 optional header')
        checksum_field = optional + 64
        security_rva, security_size = struct.unpack_from('<II', data, optional + 128)
        if security_rva or security_size:
            fail('signed', 'Signed PE resource editing is outside this codec')
        resources_rva, resources_size = struct.unpack_from('<II', data, optional + 112)
        if not resources_rva or resources_size < 16:
            fail('resource', 'PE has no resource directory')
        sections = []
        code_offset = code_size = 0
        for i in range(count):
            off = optional + optional_size + i * 40
            if off + 40 > len(data): fail('bounds', 'PE section table is truncated')
            name = data[off:off + 8].rstrip(b'\0')
            vsize, va, raw_size, raw_off = struct.unpack_from('<IIII', data, off + 8)
            if raw_off + raw_size > len(data): fail('bounds', 'PE section outside input')
            sections.append((va, max(vsize, raw_size), raw_off, raw_size))
            if name == b'.text': code_offset, code_size = raw_off, raw_size
        if not code_size: fail('variant', 'PE code section missing')
        def rva_offset(rva, size):
            for va, span, base, raw_size in sections:
                if va <= rva and rva + size <= va + min(span, raw_size):
                    return base + rva - va
            fail('bounds', 'PE resource RVA outside raw sections')
        root = rva_offset(resources_rva, resources_size)
        def resource_offset(relative, size):
            if relative < 0 or relative + size > resources_size:
                fail('bounds', 'PE resource node outside directory')
            return root + relative
        def entries(relative):
            off = resource_offset(relative, 16)
            named, ids = struct.unpack_from('<HH', data, off + 12)
            if named + ids > 2048: fail('limit', 'PE resource fanout too large')
            begin = resource_offset(relative + 16, (named + ids) * 8)
            for i in range(named + ids):
                yield struct.unpack_from('<II', data, begin + i * 8)
        found = []
        for typ, first in entries(0):
            if typ not in (1, 3) or not first & 0x80000000:
                continue
            for ident, second in entries(first & 0x7fffffff):
                if ident & 0x80000000 or not second & 0x80000000:
                    fail('variant', 'Named PE image resources are unsupported')
                for lang, third in entries(second & 0x7fffffff):
                    if lang & 0x80000000 or third & 0x80000000:
                        fail('variant', 'Unexpected PE language leaf')
                    data_entry = resource_offset(third, 16)
                    payload_rva, size, _, _ = struct.unpack_from('<IIII', data, data_entry)
                    payload_off = rva_offset(payload_rva, size)
                    if size > 2 * 1024 * 1024 or not size:
                        fail('limit', 'PE image payload outside bound')
                    found.append((f'{"CURSOR" if typ == 1 else "ICON"}/{ident}/{lang}', payload_off, size, typ))
        found.sort()
        if not found or len(found) > 128: fail('resource', 'PE icon/cursor resource set is empty or too large')
        spans = sorted((off, off + size) for _, off, size, _ in found)
        if any(a[1] > b[0] for a, b in zip(spans, spans[1:])):
            fail('overlap', 'PE image resource extents overlap')
        return State(sha256(data).digest(), len(data), checksum_field, code_offset, code_size, tuple(found))

    def inspect(self, source, config):
        self.validate_config(config)
        data = read_all(source)
        state = self.parse(data)
        members = tuple(ArchiveMember(f'member-{i:06d}', name, size, (off, size))
            for i, (name, off, size, _) in enumerate(state.members))
        return ArchiveIndex(self.codec_id, members, state)

    def _verified(self, source, index, config):
        self.validate_config(config)
        data = read_all(source)
        if type(index) is not ArchiveIndex or index.codec_id != self.codec_id or self.parse(data) != index.state:
            fail('snapshot', 'PE image source or index changed')
        return data

    @staticmethod
    def _ordinal(index, key):
        if type(key) is not str or not key.startswith('member-') or not key[7:].isdigit():
            fail('key', 'Unknown PE image resource')
        i = int(key[7:])
        if i >= len(index.members) or key != f'member-{i:06d}':
            fail('key', 'Unknown PE image resource')
        return i

    def read_member(self, source, index, key, output, config):
        data = self._verified(source, index, config)
        _, off, size, _ = index.state.members[self._ordinal(index, key)]
        if output.tell() != 0:
            fail('stream', 'PE member output must be empty')
        output.write(data[off:off + size])

    def rebuild(self, source, index, replacements, output, config):
        data = self._verified(source, index, config)
        if not isinstance(replacements, Mapping) or output.tell() != 0:
            fail('contract', 'PE rebuild needs independent empty output and member streams')
        if not replacements:
            for at in range(0, len(data), 1024 * 1024):
                output.write(data[at:at + 1024 * 1024])
            return
        changed = bytearray(data)
        for key, stream in replacements.items():
            _, off, size, _ = index.state.members[self._ordinal(index, key)]
            at = stream.tell(); stream.seek(0); payload = stream.read(size + 1); stream.seek(at)
            if len(payload) != size:
                fail('geometry', 'PE image resource replacement must keep exact byte length')
            changed[off:off + size] = payload
        field = index.state.checksum_field
        struct.pack_into('<I', changed, field, 0)
        struct.pack_into('<I', changed, field, checksum(changed, field))
        if (changed[index.state.code_offset:index.state.code_offset + index.state.code_size] !=
                data[index.state.code_offset:index.state.code_offset + index.state.code_size]):
            fail('code', 'PE code section changed')
        fresh = self.parse(bytes(changed))
        if fresh.members != index.state.members:
            fail('verify', 'PE image resource directory changed')
        for at in range(0, len(changed), 1024 * 1024):
            output.write(changed[at:at + 1024 * 1024])
