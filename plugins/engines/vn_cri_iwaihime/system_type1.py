# SPDX-License-Identifier: GPL-3.0-only
"""Add the exact RGB565 UI surface to each native Iwaihime locale bank."""

from collections import defaultdict
from collections.abc import Mapping
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, ArchiveMember
from . import cpk, system_cpk as system, texture
from .lzss_patch import rewrite
from .type1 import BGR, validate


ARCHIVE = 'vn_cri_iwaihime:system-itoc-type-one'
CONFIG = {'variant': 'iwaihime-cpk-7-14-system-bc3-and-bgr565-v1', 'compressed': False}
NESTED_COUNT = 103
NESTED_SPAN = texture.XTX_HEADER.size + 256 * 256
NESTED_LAYOUT = texture.Layout(0, 2, 256, 256, 240, 135)


def gallery_members(expanded):
    start, a, b, c = system.SLOT.unpack_from(expanded)
    end, *_ = system.SLOT.unpack_from(expanded, system.SLOT.size)
    directory_bytes = NESTED_COUNT * system.SLOT.size
    if any((a, b, c)) or end - start != directory_bytes + NESTED_COUNT * NESTED_SPAN:
        system.fail('variant', 'Unexpected Iwaihime nested system gallery extent')
    directory = expanded[start:start + directory_bytes]
    for slot, position in enumerate(system.SLOT.iter_unpack(directory)):
        offset = directory_bytes + slot * NESTED_SPAN
        if position != (offset, 0, 0, 0):
            system.fail('variant', 'Unexpected Iwaihime nested system gallery entry')
        at = start + offset
        if texture.layout(expanded[at:at + texture.XTX_HEADER.size], NESTED_SPAN) != NESTED_LAYOUT:
            system.fail('variant', 'Unexpected Iwaihime nested system gallery texture')
        view = system.View(9, at, NESTED_SPAN, NESTED_LAYOUT)
        yield ArchiveMember(f'09-gallery-{slot:05d}', f'images/system-09/gallery/{slot:05d}.xtx', NESTED_SPAN, view)


class IwaihimeExplicitSystem(system.IwaihimeSystemCpk):
    codec_id = ARCHIVE

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            system.fail('config', 'Select the exact Iwaihime system RGB565 archive variant')

    def inspect(self, source, config):
        outer = cpk.IwaihimeCpk.inspect(self, source, config)
        if len(outer.members) != 15:
            system.fail('variant', 'Iwaihime system archive requires the original fifteen native banks')
        members = []
        for bank, skin in system.BANKS.items():
            self.check()
            native = outer.state.records[bank]
            expanded = system.unpack(cpk.read(source, native.start, native.stored))
            members.extend(system.views(bank, expanded))
            if bank == 9:
                members.extend(gallery_members(expanded))
            if bank in range(4):
                start, a, b, c = system.SLOT.unpack_from(expanded, 110 * system.SLOT.size)
                end, *_ = system.SLOT.unpack_from(expanded, 111 * system.SLOT.size)
                if (a, b, c) != (0x01010101,) * 3:
                    system.fail('variant', 'Iwaihime locale bank does not have the original RGB565 slot metadata')
                validate(expanded[start:end], BGR)
                view = system.View(bank, start, end - start, BGR)
                members.append(ArchiveMember(f'{bank:02d}-00110', f'bgr565/{skin}/00110.xtx', end - start, view))
        return ArchiveIndex(self.codec_id, tuple(members), system.Snapshot(outer))

    def rebuild(self, source, index, replacements, output, config):
        outer = self.checked_system(source, index, config)
        by_bank = defaultdict(list)
        for key, stream in replacements.items():
            view = index.member(key).state
            by_bank[view.bank].append((view, stream))
        updated = {}
        for bank, edits in by_bank.items():
            self.check()
            native = outer.records[bank]
            archived = cpk.read(source, native.start, native.stored)
            original = system.unpack(archived)
            result = bytearray(original)
            for view, stream in edits:
                length = cpk.size(stream)
                if length != view.length:
                    system.fail('geometry', 'Keep the exact native Iwaihime system texture extent')
                replacement = cpk.read(stream, 0, length)
                if replacement[:texture.XTX_HEADER.size] != original[view.start:view.start + texture.XTX_HEADER.size]:
                    system.fail('metadata', 'Keep the original Iwaihime system XTX header')
                if view.layout == BGR:
                    validate(replacement, BGR)
                elif texture.layout(replacement, length) != view.layout:
                    system.fail('metadata', 'Keep the original Iwaihime system BC3 layout')
                result[view.start:view.start + length] = replacement
            if result != original:
                packed = rewrite(archived, bytes(result), self.check, maximum=system.MAX_DECODED_BANK)
                updated[bank] = (BytesIO(packed), len(packed), len(packed))
        self.rebuild_entries(source, outer, updated, output)
