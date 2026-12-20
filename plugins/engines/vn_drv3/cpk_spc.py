# SPDX-License-Identifier: GPL-3.0-only
"""Bounded clear TOC-based CPK transport for selected Danganronpa V3 text."""
# SPDX-License-Identifier: GPL-3.0-only
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath
from struct import Struct, pack_into

from plugins.vn_cri_iwaihime.cpk import PACKET, table, require_fields
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, GameAssetError

from .spc_storage import unpack


FORMAT = 'vn_drv3:cpk-spc-text'
VARIANT = 'drv3-pc-clear-cpk-toc-spc-v1'
ALIGN = 2048
MAX_ARCHIVE = 16 * 1024**3
MAX_SPC = 128 * 1024**2
MAX_REBUILT_SPC = 256 * 1024**2
MAX_TEXT = 16 * 1024**2
MAX_PREFIX = 1024**2
SPC_ENTRY = Struct('<HHIII')
ALLOWED = ('.stx', '.wrd')
HEADER_TYPES = {name: 6 for name in ('ContentOffset', 'ContentSize', 'TocOffset', 'TocSize',
                                     'EtocOffset', 'EtocSize', 'EnabledPackedSize', 'EnabledDataSize')}
HEADER_TYPES.update({name: 2 for name in ('Align', 'Version', 'Revision', 'EnableTocCrc', 'EnableFileCrc')})
HEADER_TYPES['Files'] = 4


def fail(message):
    raise GameAssetError('variant', message)


def read_at(source, start, size, *, limit=MAX_SPC):
    if not 0 <= start <= MAX_ARCHIVE or not 0 <= size <= limit:
        fail('Requested native source extent exceeds its bounded read')
    source.seek(start)
    parts = []
    while size:
        data = source.read(min(size, 1024**2))
        if not data:
            fail('Truncated Danganronpa V3 source')
        parts.append(data)
        size -= len(data)
    return b''.join(parts)


def aligned(amount, align=16):
    return (amount + align - 1) & -align


@dataclass(frozen=True, slots=True)
class Outer:
    name: str
    start: int
    size: int
    offset_field: object
    size_field: object
    expanded_field: object


@dataclass(frozen=True, slots=True)
class Inner:
    name: str
    mode: int
    stored: int
    expanded: int
    record: int
    start: int
    stop: int


@dataclass(frozen=True, slots=True)
class Snapshot:
    total: int
    prefix: bytes
    header: object
    offset_base: int
    content: int
    etoc: int
    stored: int
    outer: tuple


def packet(prefix, start, expected):
    magic, mark, size = PACKET.unpack_from(prefix, start)
    if magic != expected or mark != 255 or not 32 <= size <= len(prefix) - start - PACKET.size:
        fail('Unsupported bounded plain CPK packet')
    return table(prefix, start + PACKET.size, size)


def physical(source):
    length = source.seek(0, 2)
    if not ALIGN * 3 < length <= MAX_ARCHIVE:
        fail('Danganronpa V3 CPK exceeds its supported length')
    first = read_at(source, 0, ALIGN)
    headers, _ = packet(first, 0, b'CPK ')
    if len(headers) != 1:
        fail('CPK requires one header row')
    header = headers[0]
    require_fields(header, HEADER_TYPES)
    get = lambda key: header[key].value
    content, toc, etoc = map(get, ('ContentOffset', 'TocOffset', 'EtocOffset'))
    toc_size, etoc_size = map(get, ('TocSize', 'EtocSize'))
    blockers = ('ItocOffset', 'GtocOffset', 'HtocOffset', 'HgtocOffset', 'EnableTocCrc', 'EnableFileCrc')
    if ((get('Align'), get('Version'), get('Revision'), toc) != (ALIGN, 7, 14, ALIGN)
            or any(header.get(k) and header[k].value for k in blockers)
            or not toc + toc_size <= content <= MAX_PREFIX or content % ALIGN or etoc % ALIGN
            or not content < etoc < length or etoc + etoc_size != length
            or get('ContentSize') != etoc - content):
        fail('Unsupported Danganronpa V3 clear TOC archive')
    prefix = read_at(source, 0, content)
    rows, strings_end = packet(prefix, toc, b'TOC ')
    tail_magic, marker, tail_size = PACKET.unpack(read_at(source, etoc, PACKET.size))
    if tail_magic != b'ETOC' or marker != 255 or tail_size + PACKET.size != etoc_size:
        fail('Unsupported CPK ETOC placement')
    if len(rows) != get('Files') or PACKET.unpack_from(prefix, toc)[2] + PACKET.size != toc_size:
        fail('CPK TOC disagrees with its header')
    strings = toc + PACKET.size + 8 + int.from_bytes(prefix[toc + PACKET.size + 12:toc + PACKET.size + 16], 'big')

    def name_at(value):
        offset = strings + value
        stop = prefix.find(b'\0', offset, strings_end)
        if not strings <= offset <= stop < strings_end:
            fail('CPK name is outside its string table')
        return prefix[offset:stop].decode('utf8')

    records, names = [], set()
    for row in rows:
        require_fields(row, {'FileName': 10, 'DirName': 10, 'FileSize': 4, 'ExtractSize': 4, 'FileOffset': 6})
        path = name_at(row['DirName'].value)
        name = (path + '/' if path else '') + name_at(row['FileName'].value)
        start, size = toc + row['FileOffset'].value, row['FileSize'].value
        if (not content <= start < start + size <= etoc or start % ALIGN or size != row['ExtractSize'].value
                or name in names or any(row[k].position < 0 for k in ('FileOffset', 'FileSize', 'ExtractSize'))):
            fail('Unexpected CPK member name, compression or extent')
        names.add(name)
        records.append(Outer(name, start, size, row['FileOffset'], row['FileSize'], row['ExtractSize']))
    records.sort(key=lambda item: item.start)
    if any(a.start + a.size > b.start for a, b in zip(records, records[1:])):
        fail('CPK member extents overlap')
    stored = sum(row.size for row in records)
    if (any(get(k) != 2 * stored for k in ('EnabledPackedSize', 'EnabledDataSize'))
            or any(header[k].position < 0 for k in ('EnabledPackedSize', 'EnabledDataSize', 'ContentSize', 'EtocOffset'))):
        fail('CPK packed-size accounting differs from this edition')
    return Snapshot(length, prefix, header, toc, content, etoc, stored, tuple(records))


def spc_index(source, start, bound, *, limit=MAX_SPC):
    if not 80 <= bound <= limit:
        fail('Selected plain SPC exceeds its bounds')
    header = read_at(source, start, 80)
    count = int.from_bytes(header[40:44], 'little')
    if header[:4] != b'CPS.' or header[64:68] != b'Root' or count > 16384:
        fail('Unsupported clear SPC header')
    cursor, entries = 80, []
    for _ in range(count):
        if cursor + 32 > bound:
            fail('SPC entry header outside its source')
        mode, _, stored, expanded, namesize = SPC_ENTRY.unpack(read_at(source, start + cursor, SPC_ENTRY.size))
        begin = cursor + 32 + aligned(namesize + 1)
        stop = begin + aligned(stored)
        if not 1 <= namesize <= 1024 or stop > bound:
            fail('SPC entry extent outside its source')
        label = read_at(source, start + cursor + 32, namesize + 1)
        if label[-1] or b'\0' in label[:-1]:
            fail('SPC name is not NUL-terminated')
        entries.append(Inner(label[:-1].decode('cp932'), mode, stored, expanded, cursor, begin, stop))
        cursor = stop
    if cursor != bound:
        fail('Unqualified trailing bytes in selected SPC')
    return tuple(entries)


def rebuild_spc(raw, changes, *, limit=MAX_SPC):
    entries = spc_index(BytesIO(raw), 0, len(raw), limit=limit)
    output = bytearray(raw[:80])
    for i, item in enumerate(entries):
        data = changes.get(i)
        if data is None:
            output.extend(raw[item.record:item.stop])
            continue
        metadata = bytearray(raw[item.record:item.start])
        pack_into('<H', metadata, 0, 1)
        pack_into('<II', metadata, 4, len(data), len(data))
        output.extend(metadata)
        output.extend(data)
        output.extend(bytes(aligned(len(data)) - len(data)))
    if len(output) > limit:
        fail('Edited SPC exceeds its bounded source extent')
    return bytes(output)


class CpkSpcText:
    api_version, version, can_write = 1, '1.0.0', True
    codec_id = FORMAT

    def __init__(self, cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or set(config) != {'variant', 'spc'} or config['variant'] != VARIANT:
            fail('Select a qualified CPK/SPC projection')
        names = config['spc']
        if (type(names) not in (tuple, list) or not 1 <= len(names) <= 512
                or any(type(n) is not str or not 1 <= len(n) <= 512 or not n.lower().endswith('.spc') for n in names)
                or len(set(names)) != len(names)):
            fail('Expected exact qualified SPC names')

    def inspect(self, source, config):
        self.validate_config(config)
        try:
            outer = physical(source)
            selected = set(config['spc'])
            leaves = []
            for position, record in enumerate(outer.outer):
                self.cancellation.check()
                if record.name not in selected:
                    continue
                selected.remove(record.name)
                for index, item in enumerate(spc_index(source, record.start, record.size)):
                    suffix = PurePosixPath(item.name).suffix.lower()
                    if suffix not in ALLOWED or item.name.lower() == 'v3_font00.stx':
                        continue
                    if item.mode not in (1, 2) or not 0 < item.stored <= MAX_TEXT or not 0 < item.expanded <= MAX_TEXT:
                        fail('Unqualified SPC text extent')
                    leaf = f'{record.name}/{index:05d}{suffix}'
                    leaves.append(ArchiveMember(f'{position}-{index}', leaf, item.expanded, (position, index, item)))
            if selected or not leaves:
                fail('Qualified SPC or text entries are unavailable')
            return ArchiveIndex(FORMAT, tuple(leaves), outer)
        except (UnicodeError, OverflowError, ValueError) as error:
            if isinstance(error, GameAssetError):
                raise
            raise GameAssetError('variant', 'Malformed clear CPK/SPC tables') from error

    def read_member(self, source, index, member_key, output, config):
        member = index.member(member_key)
        position, _, item = member.state
        outer = index.state.outer[position]
        self.cancellation.check()
        raw = read_at(source, outer.start + item.start, item.stored)
        try:
            data = unpack(raw, item.mode, item.expanded)
        except ValueError as error:
            raise GameAssetError('variant', 'Malformed bounded SPC text storage', member.name) from error
        self.write(output, data)

    @staticmethod
    def write(output, data):
        for cursor in range(0, len(data), 1024**2):
            chunk = data[cursor:cursor + 1024**2]
            if output.write(chunk) != len(chunk):
                fail('Short CPK output write')

    def transfer(self, source, output, start, count):
        if not 0 <= start <= start + count <= MAX_ARCHIVE:
            fail('Requested physical copy extent is invalid')
        source.seek(start)
        while count:
            self.cancellation.check()
            data = source.read(min(count, 1024**2))
            if not data:
                fail('Short CPK source extent')
            self.write(output, data)
            count -= len(data)

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        snapshot = index.state
        groups = defaultdict(dict)
        for key, stream in replacements.items():
            self.cancellation.check()
            position, member, _ = index.member(key).state
            length = stream.seek(0, 2)
            if not 0 < length <= MAX_TEXT:
                fail('Replacement exceeds the qualified SPC text extent')
            groups[position][member] = stream
        editors = {position: self._text_editor(members) for position, members in groups.items()}
        self.rebuild_outer(source, snapshot, editors, output)

    @staticmethod
    def _text_editor(members):
        def edit(raw):
            sizes = {index: stream.seek(0, 2) for index, stream in members.items()}
            if sum(sizes.values()) > MAX_SPC:
                fail('Cumulative SPC replacements exceed their bounded extent')
            data = {index: read_at(stream, 0, sizes[index]) for index, stream in members.items()}
            return rebuild_spc(raw, data)

        return edit

    def rebuild_outer(self, source, snapshot, editors, output):
        if not editors:
            self.transfer(source, output, 0, snapshot.total)
            return
        prefix = bytearray(snapshot.prefix)
        self.write(output, prefix)
        cursor, total = snapshot.content, snapshot.stored
        for i, record in enumerate(snapshot.outer):
            self.transfer(source, output, cursor, record.start - cursor)
            start = output.tell()
            record.offset_field.patch(prefix, start - snapshot.offset_base)
            if i in editors:
                payload = editors[i](read_at(source, record.start, record.size, limit=self.outer_edit_limit))
                self.write(output, payload)
                growth = len(payload) - record.size
                self.write(output, bytes(-growth % ALIGN))
                total += growth
                record.size_field.patch(prefix, len(payload))
                record.expanded_field.patch(prefix, len(payload))
            else:
                self.transfer(source, output, record.start, record.size)
            cursor = record.start + record.size
        self.transfer(source, output, cursor, snapshot.etoc - cursor)
        etoc = output.tell()
        self.transfer(source, output, snapshot.etoc, snapshot.total - snapshot.etoc)
        for key, value in {'ContentSize': etoc - snapshot.content, 'EtocOffset': etoc,
                           'EnabledPackedSize': 2 * total, 'EnabledDataSize': 2 * total}.items():
            snapshot.header[key].patch(prefix, value)
        output.seek(0)
        self.write(output, prefix)

    outer_edit_limit = MAX_SPC
