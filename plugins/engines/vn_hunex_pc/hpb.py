"""The PC HuneX common HPAC plus separate HPB image data volumes.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from struct import Struct
from zlib import crc32

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .hesl import alias, read, write
from .hlzs import MAX_BYTES, pack, unpack
from .hgtc import layout

ID = 'vn_hunex_pc:hpb-images'
VARIANT = 'hpac-pc-hpb-graphics-v1'
COMMON = 'data/common.hpac'
VOLUMES = {'adv': 'data/adv.hpb', 'data': 'data/data.hpb'}
HEAD = Struct('<8I')
ROW = Struct('<8I')
U32 = Struct('<I')
MAX_COMMON = 32 * 1024 * 1024
MAX_VOLUME = 2**32 - 1
CHUNK = 1024 * 1024


def fail(code, message):
    raise GameAssetError(code, message)


def put(output, data):
    for offset in range(0, len(data), CHUNK):
        chunk = data[offset:offset + CHUNK]
        if output.write(chunk) != len(chunk):
            fail('stream', 'HPAC output was not written completely')


@dataclass(frozen=True, slots=True)
class Row:
    name: str
    offset: int
    stored: int
    expanded: int
    crc: int
    expanded_crc: int
    record: int


@dataclass(frozen=True, slots=True)
class Binding:
    name: str
    group: str | None
    outer: Row
    child: Row | None = None

    @property
    def size(self):
        row = self.child or self.outer
        return row.expanded or row.stored


def table(raw, volume_size, embedded):
    if type(raw) is not bytes or len(raw) < HEAD.size or raw[:8] != b'HPAC\0\x10\0\0':
        fail('variant', 'Expected a PC HPAC directory')
    _, _, count, header, names, _, _, _ = HEAD.unpack_from(raw)
    if (not 1 <= count <= 8192 or HEAD.size + ROW.size * count > names
            or not names < header <= len(raw) or (not embedded and header != len(raw))):
        fail('bounds', 'PC HPAC directory has invalid table or name boundaries')
    fields = raw[names:header].split(b'\0', count)
    if len(fields) != count + 1 or any(fields[-1]):
        fail('variant', 'PC HPAC name table has invalid padding')
    result, seen = [], set()
    for i, field in enumerate(fields[:-1]):
        try:
            name = field.decode('utf-8')
        except UnicodeDecodeError as error:
            raise GameAssetError('variant', 'Invalid PC HPAC member name encoding') from error
        if (not name or len(name) > 120 or name.casefold() in seen
                or any(not (char.isalnum() or char in '_-.') for char in name)):
            fail('path', 'PC HPAC member name is unsafe or repeated')
        seen.add(name.casefold())
        record = HEAD.size + i * ROW.size
        _, offset, stored, expanded, checksum, expanded_checksum, _, _ = ROW.unpack_from(raw, record)
        if (offset < (header if embedded else 0) or offset + stored > volume_size
                or not 0 < stored <= MAX_BYTES or not 0 <= expanded <= MAX_BYTES
                or (not expanded and expanded_checksum)):
            fail('bounds', 'PC HPAC member extent or expansion is invalid')
        result.append(Row(name, offset, stored, expanded, checksum, expanded_checksum, record))
    ordered = sorted((r.offset, r.offset + r.stored) for r in result)
    if any(a[1] > b[0] for a, b in zip(ordered, ordered[1:])):
        fail('bounds', 'PC HPAC member extents overlap')
    return tuple(result)


def raw_member(source, slot):
    source.seek(slot.offset)
    raw = b''.join(source.read(min(CHUNK, slot.stored - offset))
                   for offset in range(0, slot.stored, CHUNK))
    if type(raw) is not bytes or len(raw) != slot.stored or crc32(raw) != slot.crc:
        fail('checksum', 'HPAC stored member CRC-32 does not match its index')
    return raw


def native_member(source, slot):
    return expand_member(raw_member(source, slot), slot)


def expand_member(raw, slot):
    if not slot.expanded:
        return raw
    result = unpack(raw, slot.expanded)
    if crc32(result) != slot.expanded_crc:
        fail('checksum', 'HPAC expanded member CRC-32 does not match its index')
    return result


def graphics_members(source, group, rows):
    for i, slot in enumerate(rows):
        # These native chapter sentinels carry no CRC or asset data.
        if slot.stored == 16 and not slot.expanded and not slot.crc:
            source.seek(slot.offset)
            if source.read(16) == bytes(16):
                continue
        stored = raw_member(source, slot)
        header = unpack(stored, slot.expanded, prefix=32) if slot.expanded else stored[:32]
        name = f'{group}/{slot.name}'
        key = f'{group}-{i:04d}'
        if header.startswith(b'HPAC'):
            raw = expand_member(stored, slot)
            for j, child in enumerate(table(raw, len(raw), True)):
                if child.expanded:
                    continue
                content = raw[child.offset:child.offset + child.stored]
                if is_texture(content, child.stored):
                    if crc32(content) != child.crc:
                        fail('checksum', 'Embedded HPAC texture CRC-32 does not match its index')
                    yield f'{key}-{j:04d}', Binding(f'{name}/{child.name}', group, slot, child)
        elif header.startswith(b'HGTC'):
            count, = U32.unpack_from(header, 8)
            length = min(slot.expanded or slot.stored, 32 + 256 * ROW.size, 32 + count * ROW.size)
            header = unpack(stored, slot.expanded, prefix=length) if slot.expanded else stored[:length]
            if is_texture(header, slot.expanded or slot.stored):
                yield key, Binding(name, group, slot)


def is_texture(header, size):
    if not header.startswith(b'HGTC'):
        return False
    try:
        layout(header, size)
    except GameAssetError:
        return False
    return True


def root_member(raw, slot):
    result = raw[slot.offset:slot.offset + slot.stored]
    if slot.expanded or crc32(result) != slot.crc:
        fail('checksum', 'HPAC embedded root member has invalid checksum or encoding')
    return result


class HpbGraphics:
    api_version = 2
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT}:
            fail('config', 'Select the explicit Windows HuneX HPAC graphics package')

    def validate_context(self, config, *, context):
        self.validate_config(config)

    def snapshot(self, sources, config):
        self.validate_config(config)
        if not isinstance(sources, Mapping) or set(sources) != {COMMON, *VOLUMES.values()}:
            fail('sources', 'Supply the common index and both native image volumes')
        common = read(sources[COMMON], MAX_COMMON)
        outer = {row.name: row for row in table(common, len(common), True)}
        if not {'dialog', *VOLUMES} <= set(outer):
            fail('variant', 'Required HuneX image volume directories are missing')
        states = []
        bindings = {}
        inner = {}
        for group, name in VOLUMES.items():
            size = sources[name].seek(0, 2)
            if not 1 <= size <= MAX_VOLUME:
                fail('limit', 'HPAC data volume exceeds its native byte budget')
            metadata = root_member(common, outer[group])
            states.append((name, size, sha256(metadata).digest()))
            inner[group] = metadata
            bindings.update(graphics_members(sources[name], group, table(metadata, size, False)))
        dialog = outer['dialog']
        root_member(common, dialog)
        bindings['dialog'] = Binding('dialog', None, dialog)
        state = (sha256(common).digest(), tuple(states))
        members = tuple(ArchiveMember(key, binding.name, binding.size) for key, binding in bindings.items())
        return ArchiveIndex(ID, members, state), bindings, common, outer, inner

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config)[0]

    def checked(self, sources, index, config):
        fresh, bindings, common, outer, inner = self.snapshot(sources, config)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            fail('conflict', 'HuneX image volumes changed after inspection')
        return bindings, common, outer, inner

    def read_member(self, sources, index, key, output, config, *, context):
        @contextmanager
        def target(_key):
            yield output
        self.read_members(sources, index, (key,), target, config, context=context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        bindings, common, _, _ = self.checked(sources, index, config)
        if (type(keys) is not tuple or len(keys) > len(bindings)
                or any(type(key) is not str or key not in bindings for key in keys) or len(set(keys)) != len(keys)):
            fail('members', 'Expected known distinct HPAC member keys')
        cached, raw = None, None
        for key in keys:
            binding = bindings[key]
            pair = binding.group, binding.outer
            if pair != cached:
                group, slot = pair
                raw = root_member(common, slot) if group is None else native_member(sources[VOLUMES[group]], slot)
                cached = pair
            payload = root_member(raw, binding.child) if binding.child else raw
            with open_output(key) as target:
                if any(alias(target, source) for source in sources.values()):
                    fail('stream', 'HPAC member output aliases a native source')
                write(target, payload)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        bindings, common, outer, inner = self.checked(sources, index, config)
        if (not isinstance(replacements, Mapping) or set(replacements) - set(bindings)
                or not isinstance(outputs, Mapping) or set(outputs) != set(sources)):
            fail('sources', 'HPAC export requires every original physical output')
        streams = [*sources.values(), *outputs.values(), *replacements.values()]
        if any(alias(a, b) for i, a in enumerate(streams) for b in streams[i + 1:]):
            fail('stream', 'HPAC inputs, replacements and outputs must be distinct')
        for output in outputs.values():
            if output.seek(0, 2):
                fail('stream', 'HPAC output must start empty')
        root = bytearray(common)
        directories = {group: bytearray(blob) for group, blob in inner.items()}
        changed = {group: {} for group in VOLUMES}
        for key, stream in replacements.items():
            binding = bindings[key]
            group, slot = binding.group, binding.outer
            candidate = read(stream, MAX_BYTES)
            if len(candidate) != binding.size:
                fail('bounds', 'HPAC graphics must preserve their exact native byte length')
            layout(candidate, len(candidate))
            if group is None:
                root[slot.offset:slot.offset + slot.stored] = candidate
                U32.pack_into(root, slot.record + 16, crc32(candidate))
            else:
                changed[group].setdefault(slot, []).append((binding.child, candidate))
        for group, name in VOLUMES.items():
            source, output = sources[name], outputs[name]
            end = source.seek(0, 2)
            source.seek(0)
            for offset in range(0, end, CHUNK):
                amount = min(CHUNK, end - offset)
                chunk = source.read(amount)
                if type(chunk) is not bytes or len(chunk) != amount:
                    fail('stream', 'HPAC data volume changed during copy')
                put(output, chunk)
            for slot, edits in changed[group].items():
                old = native_member(source, slot)
                if edits[0][0] is None:
                    candidate = edits[0][1]
                else:
                    nested = bytearray(old)
                    for child, image in edits:
                        nested[child.offset:child.offset + child.stored] = image
                        U32.pack_into(nested, child.record + 16, crc32(image))
                    candidate = bytes(nested)
                if candidate == old:
                    continue
                stored = pack(candidate, raw_member(source, slot)) if slot.expanded else candidate
                padding = -end % 64
                if end + padding + len(stored) > MAX_VOLUME:
                    fail('limit', 'HPAC native output exceeds its byte budget')
                put(output, bytes(padding))
                end += padding
                put(output, stored)
                metadata = directories[group]
                for rel, value in ((4, end), (8, len(stored)), (16, crc32(stored))):
                    U32.pack_into(metadata, slot.record + rel, value)
                if slot.expanded:
                    U32.pack_into(metadata, slot.record + 20, crc32(candidate))
                end += len(stored)
            outer_slot = outer[group]
            blob = directories[group]
            root[outer_slot.offset:outer_slot.offset + outer_slot.stored] = blob
            U32.pack_into(root, outer_slot.record + 16, crc32(blob))
        write(outputs[COMMON], bytes(root))
