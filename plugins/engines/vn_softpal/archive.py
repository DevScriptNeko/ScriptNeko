# SPDX-License-Identifier: GPL-3.0-only
"""Stored Softpal PAC with native additive footer and coordinated views."""
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import os
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .clockwork_shared_ge import rebase, windows
from .clockwork_pgd_projection import pack_projection, projected_size, unpack_projection
from .graphics import BUNDLE as PGD_BUNDLE, GE, LIMIT as PGD_LIMIT, PGD, build_overlay, pack_pgd, pgd_plane, shared_ge_plane, unpack_pgd
from .scenario import BUNDLE, MAX_BYTES, MEMBER_KEY, MEMBER_NAME, NATIVE_NAMES, pack_parts, unpack_parts

CODEC = 'vn_softpal:pac'
VARIANT = 'softpal-stored-additive-eof-v1'
HEADER_SIZE = 2052
ENTRY = struct.Struct('<32sII')
FOOTER = struct.Struct('<I4s')
MAX_ARCHIVE = 1024**3
MAX_ENTRIES = 16000
MAX_ENTRY = 128 * 1024**2
CHUNK = 1024**2


def fail(code, message):
    raise GameAssetError(code, message)


def size(stream):
    position = stream.tell()
    length = stream.seek(0, 2)
    stream.seek(position)
    if type(length) is not int or length < 0:
        fail('stream', 'Expected a bounded seekable PAC stream')
    return length


def read(stream, offset, amount):
    stream.seek(offset)
    data = stream.read(amount)
    if type(data) is not bytes or len(data) != amount:
        fail('truncated', 'Softpal PAC read was incomplete')
    return data


def write(stream, data):
    if stream.write(data) != len(data):
        fail('stream', 'Softpal PAC write was incomplete')


def blocks(stream, offset, length):
    for cursor in range(offset, offset + length, CHUNK):
        yield read(stream, cursor, min(CHUNK, offset + length - cursor))


def fingerprint(source, length):
    digest = sha256()
    checksum = 0
    for block in blocks(source, 0, length):
        digest.update(block)
        checksum += sum(block)
    return digest.digest(), checksum & 0xFFFFFFFF


def aliases(first, second):
    if first is second:
        return True
    try:
        a, b = os.fstat(first.fileno()), os.fstat(second.fileno())
    except (AttributeError, OSError):
        return False
    return bool(a.st_ino and b.st_ino and (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino))


@dataclass(frozen=True)
class Record:
    label: bytes
    name: str
    start: int
    length: int


@dataclass(frozen=True)
class Snapshot:
    header: bytes
    source_size: int
    digest: bytes
    records: tuple[Record, ...]
    scenario: tuple[int, ...]
    dependencies: tuple[tuple[int, int], ...]
    config: tuple[tuple, ...]


def native_view(record, source, graphics):
    head = read(source, record.start, min(record.length, 8))
    if head == b'\x89PNG\r\n\x1a\n' and record.name.lower().endswith('.pgd'):
        return f'png/{record.name}.png'
    if head.startswith(b'BM') and record.name.lower().endswith('.bmp'):
        return f'bmp/{record.name}'
    if graphics and record.name.lower().endswith('.tga'):
        return f'tga/{record.name}.tga'
    return f'native/{record.name}'


def graphics_directory(source, records, names):
    bases, overlays = {}, {}
    for ordinal, record in enumerate(records):
        if not record.name.lower().endswith('.pgd') or record.length < 40:
            continue
        head = read(source, record.start, min(record.length, 56))
        if head.startswith(GE):
            method, = struct.unpack_from('<H', head, 28)
            length, = struct.unpack_from('<I', head, 36)
            if method in (0, 3) and length + 40 == record.length:
                bases[ordinal] = method
        if head.startswith(PGD) and len(head) == 56:
            try:
                name = head[14:48].split(b'\0', 1)[0].decode('ascii').upper()
            except UnicodeDecodeError as error:
                raise GameAssetError('dependency', 'Invalid Softpal PGD3 base label') from error
            overlays[ordinal] = names.get(name)
    for baseline in overlays.values():
        if baseline not in bases or bases[baseline] != 3:
            fail('dependency', 'Softpal PGD3 requires a qualified same-archive GE mode-3 base')
    return bases, overlays


class SoftpalPac:
    api_version = 1
    codec_id = CODEC
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) not in ({'variant', 'scenario'}, {'variant', 'scenario', 'graphics'},
                                      {'variant', 'scenario', 'graphics', 'independent_shared_ge'})
                or 'independent_shared_ge' in config and (config['independent_shared_ge'] is not True or config['scenario'])
                or 'graphics' in config and config['graphics'] is not True
                or config.get('variant') != VARIANT or type(config.get('scenario')) is not bool):
            fail('config', 'Select the explicit Softpal PAC variant and scenario layout')

    def _editable_windows(self, source, records, dependencies):
        return windows(source, records, dependencies, read)

    def inspect(self, source, config):
        self.validate_config(config)
        length = size(source)
        if not HEADER_SIZE + ENTRY.size + FOOTER.size <= length <= MAX_ARCHIVE:
            fail('limit', 'Softpal PAC exceeds the supported archive bounds')
        header = read(source, 0, HEADER_SIZE)
        magic, _, count = struct.unpack_from('<4sII', header)
        if magic != b'PAC ' or not 1 <= count <= MAX_ENTRIES:
            fail('signature', 'Expected a bounded Softpal PAC directory')
        payload_end = length - FOOTER.size
        cursor = HEADER_SIZE + ENTRY.size * count
        if cursor > payload_end:
            fail('truncated', 'Softpal PAC directory exceeds its file')
        table = read(source, HEADER_SIZE, count * ENTRY.size)
        records, members, names = [], [], {}
        for ordinal, (label, amount, start) in enumerate(ENTRY.iter_unpack(table)):
            name, _, padding = label.partition(b'\0')
            try:
                name = name.decode('ascii')
            except UnicodeDecodeError as error:
                raise GameAssetError('member_name', 'Softpal PAC member names must be plain ASCII') from error
            if (not name or any(padding) or '/' in name or '\\' in name or name.upper() in names
                    or start != cursor or amount > MAX_ENTRY or start + amount > payload_end):
                fail('structure', 'Invalid Softpal PAC directory member or extent')
            record = Record(label, name, start, amount)
            names[name.upper()] = ordinal
            records.append(record)
            cursor += amount
        if cursor != payload_end:
            fail('structure', 'Softpal PAC payload does not close at the native footer')
        expected, magic = FOOTER.unpack(read(source, payload_end, FOOTER.size))
        digest, checksum = fingerprint(source, payload_end)
        if magic != b'EOF ' or expected != checksum:
            fail('checksum', 'Softpal PAC additive footer does not match')
        scenario = ()
        if config['scenario']:
            if any(n not in names for n in NATIVE_NAMES):
                fail('structure', 'Softpal PAC scenario lacks a required native input')
            scenario = tuple(names[n] for n in NATIVE_NAMES)
            bundled_size = BUNDLE.size + sum(records[i].length for i in scenario)
            if bundled_size > MAX_BYTES:
                fail('limit', 'Softpal PAC scenario exceeds the bounded projection')
            members.append(ArchiveMember(MEMBER_KEY, MEMBER_NAME, bundled_size))
        graphics = config.get('graphics', False)
        bases, overlays = graphics_directory(source, records, names) if graphics else ({}, {})
        shared_bases = set(overlays.values())
        editable_bases = self._editable_windows(source, records, overlays) if config.get('independent_shared_ge') else {}
        for ordinal, record in enumerate(records):
            if ordinal in scenario:
                continue
            if ordinal in overlays:
                if config.get('independent_shared_ge'):
                    crop_header = read(source, record.start, 12)
                    width, height = struct.unpack_from('<2H', crop_header, 8)
                    bundled_size = projected_size(width, height)
                else:
                    bundled_size = PGD_BUNDLE.size + record.length + records[overlays[ordinal]].length
                if bundled_size > PGD_LIMIT:
                    fail('limit', 'Softpal PGD3 dependency exceeds its bounded projection')
                members.append(ArchiveMember(str(ordinal), f'pgd/{record.name}', bundled_size, ordinal))
            elif ordinal in editable_bases or ordinal in bases and ordinal not in shared_bases:
                members.append(ArchiveMember(str(ordinal), f'ge/{record.name}', record.length, ordinal))
            else:
                members.append(ArchiveMember(str(ordinal), native_view(record, source, graphics), record.length, ordinal))
        state = Snapshot(header, length, digest, tuple(records), scenario, tuple(overlays.items()), tuple(sorted(config.items())))
        return ArchiveIndex(self.codec_id, tuple(members), state)

    def _snapshot(self, source, index, config):
        self.validate_config(config)
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot
                or index.state.config != tuple(sorted(config.items())) or size(source) != index.state.source_size):
            fail('conflict', 'Softpal PAC snapshot does not match the current source')
        return index.state

    def read_member(self, source, index, member_key, output, config):
        state = self._snapshot(source, index, config)
        member = index.member(member_key)
        if aliases(source, output):
            fail('stream', 'Softpal PAC input and output must be distinct')
        if member_key == MEMBER_KEY and state.scenario:
            try:
                raw = pack_parts(tuple(read(source, state.records[i].start, state.records[i].length) for i in state.scenario))
            except FormatError as error:
                raise GameAssetError('structure', 'Invalid coordinated Softpal scenario') from error
            write(output, raw)
            return
        ordinal = member.state
        if type(ordinal) is not int or not 0 <= ordinal < len(state.records) or ordinal in state.scenario:
            fail('unknown_member', 'Softpal PAC member has no qualified extent')
        record = state.records[ordinal]
        if member.name.startswith('pgd/'):
            baseline = state.records[dict(state.dependencies)[ordinal]]
            native = read(source, record.start, record.length)
            base = read(source, baseline.start, baseline.length)
            if config.get('independent_shared_ge'):
                write(output, pack_projection(pgd_plane(native, shared_ge_plane(base))))
            else:
                write(output, pack_pgd(native, base))
            return
        for block in blocks(source, record.start, record.length):
            write(output, block)

    def rebuild(self, source, index, replacements, output, config):
        state = self._snapshot(source, index, config)
        current = self.inspect(source, config)
        if current.state != state or index.members != current.members:
            fail('conflict', 'Softpal PAC source differs from the captured snapshot')
        if (not isinstance(replacements, Mapping) or len(replacements) > len(current.members)
                or aliases(source, output) or size(output) != 0 or output.tell() != 0):
            fail('contract', 'Softpal PAC rebuild requires bounded inputs and a fresh output')
        changes = {}
        streams = set()
        for key, replacement in replacements.items():
            if type(key) is not str or key in streams or aliases(replacement, output) or aliases(replacement, source):
                fail('contract', 'Softpal PAC replacements require unique member keys and separate streams')
            streams.add(key)
            member = current.member(key)
            length = size(replacement)
            if not 1 <= length <= MAX_ENTRY:
                fail('limit', 'Softpal PAC replacement exceeds its member bounds')
            if key == MEMBER_KEY:
                if length > MAX_BYTES:
                    fail('limit', 'Softpal scenario replacement exceeds its member bounds')
                try:
                    parts = unpack_parts(read(replacement, 0, length))
                except FormatError as error:
                    raise GameAssetError('structure', 'Invalid Softpal scenario replacement') from error
                point = state.records[state.scenario[-1]]
                if parts[-1] != read(source, point.start, point.length):
                    fail('conflict', 'Softpal scenario replacement changes the native point table')
                changes.update(zip(state.scenario, parts))
            else:
                changes[member.state] = (replacement, length)
        if len(streams) != len(replacements):
            fail('contract', 'Softpal PAC replacement mapping changed')
        shared_bases = {base for _, base in state.dependencies}
        selected_bases = shared_bases.intersection(changes)
        dependent_members = dict(state.dependencies)
        if selected_bases and not config.get('independent_shared_ge'):
            fail('dependency', 'Shared Softpal PGD3 bases must remain byte-identical')
        qualified = self._editable_windows(source, state.records, dependent_members) if selected_bases else {}
        if not selected_bases <= qualified.keys():
            fail('dependency', 'The shared base has no common editable area across its dependent images')
        for ordinal, base_ordinal in state.dependencies:
            if ordinal not in changes:
                continue
            replacement, amount = changes[ordinal]
            if amount > PGD_LIMIT:
                fail('limit', 'Softpal PGD3 replacement exceeds its dependency bound')
            base = state.records[base_ordinal]
            original_base = read(source, base.start, base.length)
            original_overlay = state.records[ordinal]
            native = read(replacement, 0, amount)
            if config.get('independent_shared_ge'):
                stock = read(source, original_overlay.start, original_overlay.length)
                overlay = build_overlay(stock, shared_ge_plane(original_base), unpack_projection(native))
            else:
                overlay, recorded_base = unpack_pgd(native)
                if recorded_base != original_base or overlay[:48] != read(source, original_overlay.start, 48):
                    fail('dependency', 'Softpal PGD3 replacement changes the original dependency or crop header')
            changes[ordinal] = overlay
        rebase(source, state.records, dependent_members, changes,
               {base: qualified[base] for base in selected_bases}, read)
        position = HEADER_SIZE + len(state.records) * ENTRY.size
        table = bytearray()
        for ordinal, record in enumerate(state.records):
            replacement = changes.get(ordinal)
            amount = (len(replacement) if type(replacement) is bytes else replacement[1]) if replacement is not None else record.length
            if position + amount + FOOTER.size > MAX_ARCHIVE:
                fail('limit', 'Rebuilt Softpal PAC exceeds its byte budget')
            table.extend(ENTRY.pack(record.label, amount, position))
            position += amount
        checksum = sum(state.header) + sum(table)
        write(output, state.header)
        write(output, table)
        for ordinal, record in enumerate(state.records):
            replacement = changes.get(ordinal)
            if replacement is None:
                payload = blocks(source, record.start, record.length)
            elif type(replacement) is bytes:
                payload = (replacement,)
            else:
                payload = blocks(replacement[0], 0, replacement[1])
            for block in payload:
                write(output, block)
                checksum += sum(block)
        write(output, FOOTER.pack(checksum & 0xFFFFFFFF, b'EOF '))
