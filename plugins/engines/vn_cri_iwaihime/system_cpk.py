# SPDX-License-Identifier: GPL-3.0-only
"""Independent editable BC3 textures inside qualified system CPK banks."""

from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from contextlib import nullcontext
from io import BytesIO
import struct

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from . import cpk, lzss, texture


ARCHIVE = 'vn_cri_iwaihime:system-itoc'
VARIANT = 'iwaihime-cpk-7-14-system-bc3-v1'
BANKS = {0: 'ja', 1: 'en', 2: 'zh-hans', 3: 'zh-hant', 5: 'system-05', 6: 'system-06', 7: 'system-07',
         8: 'system-08', 9: 'system-09', 10: 'system-10', 11: 'system-11', 12: 'system-12', 13: 'system-13'}
MAX_DECODED_BANK = 64 * 1024**2
SLOT = struct.Struct('<4I')
BANK_TAGS = (0x01010101, 0x02020202, 0x03030303)


@dataclass(frozen=True)
class View:
    bank: int
    start: int
    length: int
    layout: texture.Layout


@dataclass(frozen=True)
class Snapshot:
    outer: ArchiveIndex


def fail(code, message):
    raise GameAssetError(code, message)


def unpack(raw):
    try:
        return lzss.unpack(raw, maximum=MAX_DECODED_BANK)
    except FormatError as error:
        raise GameAssetError(error.code, 'Invalid qualified Iwaihime system bank') from error


def views(bank, expanded):
    if len(expanded) < SLOT.size:
        fail('variant', 'Truncated Iwaihime system graphics table')
    size, = struct.unpack_from('<I', expanded)
    if not SLOT.size <= size <= 1024 * SLOT.size or size % SLOT.size or size >= len(expanded):
        fail('variant', 'Invalid Iwaihime system graphics directory size')
    slots = tuple(SLOT.iter_unpack(expanded[:size]))
    positions = tuple(row[0] for row in slots)
    if positions != tuple(sorted(set(positions))) or positions[-1] >= len(expanded):
        fail('variant', 'Iwaihime system graphics directory offsets overlap')
    result = []
    for ordinal, ((start, declared, meta0, meta1), end) in enumerate(zip(slots, (*positions[1:], len(expanded)))):
        raw = expanded[start:end]
        if not raw.startswith(texture.SIGNATURE):
            continue
        if raw[4:5] != b'\x02':  # The font and unknown channel modes are opaque.
            continue
        # Tagged rows repeat their bank tag in all three metadata words.
        if declared not in (0, len(raw)) and not (declared in BANK_TAGS and declared == meta0 == meta1):
            fail('variant', 'Unqualified Iwaihime system slot metadata')
        layout = texture.layout(raw, len(raw))
        path = f'images/{BANKS[bank]}/{ordinal:05d}.xtx'
        result.append(ArchiveMember(f'{bank:02d}-{ordinal:05d}', path, len(raw), View(bank, start, len(raw), layout)))
    if not result:
        fail('variant', 'Qualified Iwaihime system bank has no editable BC3 textures')
    return tuple(result)


class IwaihimeSystemCpk(cpk.IwaihimeCpk):
    codec_id = ARCHIVE
    allow_low_table = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': VARIANT, 'compressed': False}:
            fail('config', 'Select the exact Iwaihime system CPK variant')

    @staticmethod
    def describe(source, offset, stored, native, compressed):
        if stored != native:
            fail('variant', 'Iwaihime system CPK must preserve stored bank sizes')
        return None

    def inspect(self, source, config):
        outer = super().inspect(source, config)
        if len(outer.members) != 15:
            fail('variant', 'Iwaihime system archive requires its complete 15-bank directory')
        members = []
        for bank in BANKS:
            self.check()
            member = outer.state.records[bank]
            expanded = unpack(cpk.read(source, member.start, member.stored))
            members.extend(views(bank, expanded))
        return ArchiveIndex(self.codec_id, tuple(members), Snapshot(outer))

    def checked_system(self, source, index, config):
        if type(index) is not ArchiveIndex or index.codec_id != self.codec_id or type(index.state) is not Snapshot:
            fail('snapshot', 'Expected the original Iwaihime system CPK snapshot')
        return super().checked(source, index.state.outer, config)

    def read_member(self, source, index, member_key, output, config):
        self.read_members(source, index, (member_key,), lambda _: nullcontext(output), config)

    def read_members(self, source, index, keys, open_output, config):
        outer = self.checked_system(source, index, config)
        current, expanded = None, None
        for key in keys:
            self.check()
            view = index.member(key).state
            if view.bank != current:
                member = outer.records[view.bank]
                expanded = unpack(cpk.read(source, member.start, member.stored))
                current = view.bank
            with open_output(key) as output:
                cpk.write(output, expanded[view.start:view.start + view.length])

    def rebuild(self, source, index, replacements, output, config):
        outer = self.checked_system(source, index, config)
        by_bank = defaultdict(list)
        for key, incoming in replacements.items():
            view = index.member(key).state
            by_bank[view.bank].append((view, incoming))
        changed = {}
        for bank, items in by_bank.items():
            self.check()
            member = outer.records[bank]
            original = unpack(cpk.read(source, member.start, member.stored))
            expanded = bytearray(original)
            for view, incoming in items:
                amount = cpk.size(incoming)
                if amount != view.length:
                    fail('geometry', 'Keep the native Iwaihime system texture extent')
                raw = cpk.read(incoming, 0, amount)
                if texture.layout(raw, amount) != view.layout or raw[:texture.XTX_HEADER.size] != expanded[view.start:view.start + texture.XTX_HEADER.size]:
                    fail('metadata', 'Iwaihime system texture metadata changed')
                expanded[view.start:view.start + amount] = raw
            if expanded == original:
                continue
            packed = lzss.pack(bytes(expanded), maximum=MAX_DECODED_BANK)
            changed[bank] = (BytesIO(packed), len(packed), len(packed))
        self.rebuild_entries(source, outer, changed, output)


def output_context(stream):
    from contextlib import nullcontext
    return nullcontext(stream)
