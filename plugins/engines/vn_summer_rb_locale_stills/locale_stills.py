# SPDX-License-Identifier: GPL-3.0-only
"""Offer plain CZ bases with exact adjacent locale siblings in build 22108909."""

from collections import Counter
from collections.abc import Mapping
from contextlib import ExitStack
from struct import unpack_from
from tempfile import TemporaryFile

from plugins.vn_luca.archive import LucaPakCodec, _Snapshot, _aliases, _fail, _length
from plugins.vn_luca.cz import MAX_BYTES
from plugins.vn_luca.summer_safe_stills import EVENT, OTHER, PARTS, SYSTEM, SummerMixedArtArchive
from scriptneko.sdk import ArchiveIndex, ArchiveMember


ROSTERS = {EVENT: (15, 0), OTHER: (370, 1), PARTS: (5, 0), SYSTEM: (18, 0)}
PREFIX = 'native-preserved/'


def locale_bases(state, members):
    offset, = unpack_from('<I', state.metadata, 36)
    flags = state.metadata[offset:offset + len(members)]
    names = tuple(row.name.removeprefix(PREFIX).casefold() for row in members)
    admitted, unproved = {}, []
    for ordinal, flag in enumerate(flags):
        if not flag:
            continue
        if flag not in (2, 3):
            _fail('variant', 'The archive contains an unsupported locale descriptor')
        count = {2: 1, 3: 2}[flag]
        end = ordinal + 1 + count
        if end > len(flags) or any(flags[ordinal + 1:end]):
            _fail('variant', 'The language group must occupy adjacent unflagged records')
        base = names[ordinal]
        suffixes = tuple(name[len(base):].lstrip('_') if name.startswith(base) else ''
                         for name in names[ordinal + 1:end])
        if suffixes in ({('en',), ('enzc',)} if flag == 2 else {('en', 'zc')}):
            admitted[ordinal] = tuple(range(ordinal + 1, end))
        else:
            unproved.append((ordinal, suffixes))
    return admitted, tuple(unproved)


class SummerLocaleStillsArchive(SummerMixedArtArchive):
    codec_id = 'vn_summer_rb_locale_stills:localized-still-archive'

    def _index(self, source, config, *, geometry):
        original = super()._index(source, config, geometry=geometry)
        promoted, deferred = locale_bases(original.state, original.members)
        if (len(promoted), len(deferred)) != ROSTERS[config['variant']]:
            _fail('variant', 'The archive locale roster differs from this exact Summer Pockets edition')
        if deferred and deferred != ((869, ('1', 'en')),):
            _fail('variant', 'The preserved ambiguous language record differs from the known roster')
        members = tuple(ArchiveMember(row.key, row.name.removeprefix(PREFIX), row.size, row.state)
                        if row.state.ordinal in promoted else row for row in original.members)
        snap = original.state
        state = _Snapshot(snap.size, snap.metadata, snap.signature, snap.block_size, snap.flags,
                          snap.unknown_padding, members, snap.table_at, snap.checksum_at)
        return ArchiveIndex(self.codec_id, members, state)

    def rebuild(self, source, index, replacements, output, config):
        canonical = self._checked(source, index, config)
        if not isinstance(replacements, Mapping):
            _fail('stream', 'Summer Pockets locale art requires mapped replacement streams')
        approved, total = {}, 0
        with ExitStack() as scope:
            for key, replacement in replacements.items():
                member = canonical.member(key)
                if member.name.startswith(PREFIX):
                    _fail('variant', 'An unqualified locale group or non-image record must remain unchanged')
                stock = self._read(source, member.state.offset, min(member.size, 64))
                shape = self.header(stock)
                if shape is None:
                    _fail('variant', 'A locale replacement requires a qualified native CZ member')
                if _aliases(replacement, source) or _aliases(replacement, output):
                    _fail('stream', 'Summer Pockets locale art needs independent streams')
                length = _length(replacement)
                total += length
                if not 28 <= length <= MAX_BYTES or total > 4 * 1024**3:
                    _fail('limit', 'Summer Pockets locale image edit exceeds its byte budget')
                raw = self._read(replacement, 0, length)
                size, = unpack_from('<I', stock, 4)
                if raw[:size] != stock[:size]:
                    _fail('variant', 'The replacement must preserve the complete original CZ header')
                self.images._parse(raw, shape[0])
                spool = scope.enter_context(TemporaryFile())
                spool.write(raw)
                approved[key] = spool
            LucaPakCodec.rebuild(self, source, index, approved, output, config)


class SummerOrdinalArchive(SummerLocaleStillsArchive):
    """Expose the exact native sheet without guessing language or splitting frames."""
    codec_id = 'vn_summer_rb_locale_stills:ordinal-still-archive'

    def _index(self, source, config, *, geometry):
        index = super()._index(source, config, geometry=geometry)
        rows = list(index.members)
        group = rows[869:873]
        if (config['variant'] != OTHER or len(group) != 4
                or not group[0].name.startswith(PREFIX)):
            _fail('variant', 'Expected the original four-record native sheet group')
        sheet = group[0]
        if tuple(m.name for m in group[1:]) != tuple(sheet.name.removeprefix(PREFIX) + suffix for suffix in ('1', 'en', 'zc')):
            _fail('variant', 'Unexpected native sheet siblings')
        headers = [self._read(source, m.state.offset, 16) for m in group[1:]]
        if headers != [bytes.fromhex('435a3000400000008007b80108000400')] + [bytes.fromhex('435a33001c0000008007380420000400')] * 2:
            _fail('variant', 'Unexpected sibling layouts')
        header = self._read(source, sheet.state.offset, 16)
        if header != bytes.fromhex('435a33001c0000008007700820000400'):
            _fail('variant', 'Expected the original full 1920 by 2160 CZ3 sheet')
        rows[869] = ArchiveMember(sheet.key, sheet.name.removeprefix(PREFIX), sheet.size, sheet.state)
        snap = index.state
        members = tuple(rows)
        state = _Snapshot(snap.size, snap.metadata, snap.signature, snap.block_size, snap.flags,
                          snap.unknown_padding, members, snap.table_at, snap.checksum_at)
        return ArchiveIndex(self.codec_id, members, state)
