# SPDX-License-Identifier: GPL-3.0-only
"""Exact Steam Edo Blossoms part-2 PAC with one externally prepared logo."""

from hashlib import sha256
from struct import pack_into

from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .archive import HEADER, ROW, exact
from .huffman import compress, decompress


ID = 'vn_dwpack:edo-logo-pac'
VERSION = '1.0.0'
STOCK_SIZE = 1_114_516_529
STOCK_SHA = 'da241edc0914b535679fa8d710b2ba3e9ab22c0ae542211f4015fea86dc9f6e7'
LOW_NAME = 'logo_vita_if_low.usm'
HIGH_NAME = 'logo_vita_if.usm'
LOW_SIZE = 5_303_068
LOW_SHA = 'bee90d0d49d87b85f6af243a7bef98b2a6e7c2e2e48c973d881f0d25717bdfff'
HIGH_SHA = 'bfed166f26863eba581d54caf24a6c7c9f33da8a78c552ff9ac9d3ec354dba54'
MEMBERS = (ArchiveMember('131081', LOW_NAME, LOW_SIZE),)
MIB = 1024**2


def require(condition, code='source_changed'):
    if not condition:
        raise GameAssetError(code, 'Edo Blossoms native movie archive does not match the qualified logo route')


def pinned(source):
    require(source.seek(0, 2) == STOCK_SIZE)
    source.seek(0)
    digest = sha256()
    remaining = STOCK_SIZE
    while remaining:
        data = exact(source, min(MIB, remaining))
        digest.update(data)
        remaining -= len(data)
    require(digest.hexdigest() == STOCK_SHA)


def directory(source):
    source.seek(0)
    header = exact(source, HEADER.size)
    require(HEADER.unpack(header) == (b'DW_PACK\0', 0, 14, 2))
    table = exact(source, 14 * ROW.size)
    prefix = header + table
    cursor = len(prefix)
    entries = []
    for i, (zero, identity, field, other, stored, expanded, packed, relative) in enumerate(ROW.iter_unpack(table)):
        name, sep, pad = field.partition(b'\0')
        require(sep and not any(pad) and (zero, other, packed) == (0, 0, 1)
                and identity == 131072 + i and relative + len(prefix) == cursor
                and 0 < stored <= 256*MIB and 0 < expanded <= 256*MIB)
        entries.append((name, cursor, stored, expanded))
        cursor += stored
    require(cursor == source.seek(0, 2) and len({row[0] for row in entries}) == 14
            and entries[8][0] == HIGH_NAME.encode() and entries[9][0] == LOW_NAME.encode())
    return prefix, entries


def member(source, row, digest):
    _, offset, stored, expanded = row
    require(0 < stored < 8*MIB and 0 < expanded < 8*MIB)
    source.seek(offset)
    raw = decompress(exact(source, stored), expanded)
    require(sha256(raw).hexdigest() == digest)
    return raw


def stream_copy(source, output, start, stop, check):
    source.seek(start)
    while start < stop:
        check()
        data = exact(source, min(MIB, stop - start))
        require(output.write(data) == len(data), 'output_changed')
        start += len(data)


class EdoLogoArchive:
    codec_id = ID
    version = VERSION
    api_version = 1
    can_write = True

    @staticmethod
    def validate_config(config):
        require(not config, 'config')

    def inspect(self, source, config):
        self.validate_config(config)
        pinned(source)
        _, entries = directory(source)
        member(source, entries[9], LOW_SHA)
        return ArchiveIndex(ID, MEMBERS, STOCK_SHA)

    def _check(self, source, index, config):
        self.validate_config(config)
        require(type(index) is ArchiveIndex and index.codec_id == ID and index.state == STOCK_SHA
                and index.members is MEMBERS, 'contract')
        pinned(source)

    def read_member(self, source, index, member_key, output, config):
        self._check(source, index, config)
        index.member(member_key)
        _, entries = directory(source)
        raw = member(source, entries[9], LOW_SHA)
        require(source is not output and output.write(raw) == len(raw), 'output_changed')

    def rebuild(self, source, index, replacements, output, config):
        require(source is not output and not replacements, 'contract')
        self._check(source, index, config)
        stream_copy(source, output, 0, STOCK_SIZE, lambda: None)

    @staticmethod
    def exact_logo(source):
        _, entries = directory(source)
        require(len(member(source, entries[8], HIGH_SHA)) == entries[8][3])
        return member(source, entries[9], LOW_SHA)

    @staticmethod
    def write_prepared(source, output, rebuilt, check):
        prefix, entries = directory(source)
        _, start, old_stored, _ = entries[9]
        packed = compress(rebuilt)
        require(0 < len(packed) < 8*MIB and 0 < len(rebuilt) < 8*MIB
                and decompress(packed, len(rebuilt)) == rebuilt, 'output_changed')
        delta = len(packed) - old_stored
        revised_prefix = bytearray(prefix)
        pack_into('<II', revised_prefix, HEADER.size + 9*ROW.size + 272, len(packed), len(rebuilt))
        for i, (_, offset, _, _) in enumerate(entries[10:], 10):
            pack_into('<I', revised_prefix, HEADER.size + i*ROW.size + 284, offset + delta - len(prefix))
        require(output.write(revised_prefix) == len(prefix), 'output_changed')
        stream_copy(source, output, len(prefix), start, check)
        require(output.write(packed) == len(packed), 'output_changed')
        old_end = start + old_stored
        stream_copy(source, output, old_end, STOCK_SIZE, check)
        return ((len(prefix), len(prefix), start - len(prefix)),
                (old_end, start + len(packed), STOCK_SIZE - old_end))
