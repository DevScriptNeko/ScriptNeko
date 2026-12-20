# SPDX-License-Identifier: GPL-3.0-only
"""Map admitted SDK mip projections to exact native SPC bank extents."""
from dataclasses import dataclass
from io import BytesIO

from scriptneko.sdk import GameAssetError
from scriptneko.sdk import MAX_IMAGE_BYTES

from .cpk_spc import MAX_REBUILT_SPC, read_at, rebuild_spc, spc_index
from .spc_storage import unpack
from .texture_image import HEADER, MAGIC, layout, levels


@dataclass(frozen=True)
class TextureExtent:
    bank_member: int
    start: int
    length: int


@dataclass(frozen=True)
class NativeTexture:
    width: int
    height: int
    pixel_format: int
    extents: tuple[TextureExtent, ...]

    def header(self):
        return HEADER.pack(MAGIC, self.width, self.height, self.pixel_format, len(self.extents))


def _bank(source, entries, bank_member, cache, origin):
    if not 0 <= bank_member < len(entries):
        raise GameAssetError('bounds', 'Native texture bank is outside the SPC directory')
    if bank_member not in cache:
        member = entries[bank_member]
        if not member.name.lower().endswith(('.srdi', '.srdv')) or not 0 < member.expanded <= MAX_REBUILT_SPC:
            raise GameAssetError('variant', 'Expected a qualified SPC texture bank')
        stored = read_at(source, origin + member.start, member.stored, limit=MAX_REBUILT_SPC)
        cache[bank_member] = unpack(stored, member.mode, member.expanded)
    return cache[bank_member]


def _mips(source, entries, texture, cache, origin=0):
    spans = levels(texture.pixel_format, texture.width, texture.height, len(texture.extents))
    for extent, (_, _, start, end) in zip(texture.extents, spans, strict=True):
        bank = _bank(source, entries, extent.bank_member, cache, origin)
        stop = extent.start + extent.length
        if not 0 <= extent.start < stop <= len(bank) or extent.length != end - start:
            raise GameAssetError('bounds', 'Native mip is not an exact, bounded bank extent')
        yield bank, extent, start, end


def project_texture(source, entries, texture, banks, *, origin=0):
    projection_size(texture)
    parts = [texture.header()]
    for bank, extent, _, _ in _mips(source, entries, texture, banks, origin):
        parts.append(memoryview(bank)[extent.start:extent.start + extent.length])
    raw = b''.join(parts)
    layout(raw)
    return raw


def read_texture(spc, texture):
    source = BytesIO(spc)
    entries = spc_index(source, 0, len(spc), limit=MAX_REBUILT_SPC)
    return project_texture(source, entries, texture, {})


def projection_size(texture):
    size = HEADER.size + sum(extent.length for extent in texture.extents)
    if not HEADER.size < size <= MAX_IMAGE_BYTES:
        raise GameAssetError('bounds', 'Native texture projection exceeds the SDK image byte limit')
    return size


def rebuild_spc_textures(spc, replacements, text_members=None):
    """Write coexisting textures together, preserving every unselected bank byte."""
    source = BytesIO(spc)
    entries = spc_index(source, 0, len(spc), limit=MAX_REBUILT_SPC)
    banks = {}
    changes = {}
    intervals = {}
    for texture, revised in replacements.items():
        layout(revised)
        if len(revised) != projection_size(texture) or revised[:HEADER.size] != texture.header():
            raise GameAssetError('geometry', 'Revised mip chain differs from the admitted native geometry')
        for bank, extent, start, end in _mips(source, entries, texture, banks):
            view = memoryview(revised)[start:end]
            stop = extent.start + extent.length
            different = view != memoryview(bank)[extent.start:stop]
            intervals.setdefault(extent.bank_member, []).append((extent.start, stop, view, different))
    for bank_member, ranges in intervals.items():
        ordered = sorted(ranges, key=lambda item: item[0])
        if any(left[1] > right[0] for left, right in zip(ordered, ordered[1:])):
            raise GameAssetError('variant', 'Revised native texture extents overlap')
        if any(different for _, _, _, different in ordered):
            output = bytearray(banks[bank_member])
            for start, stop, view, different in ordered:
                if different:
                    output[start:stop] = view
            changes[bank_member] = bytes(output)
    if text_members:
        for index, value in text_members.items():
            if (type(index) is not int or not 0 <= index < len(entries)
                    or not entries[index].name.lower().endswith(('.stx', '.wrd'))):
                raise GameAssetError('variant', 'Expected an admitted text member index')
            changes[index] = value
    return rebuild_spc(spc, changes, limit=MAX_REBUILT_SPC) if changes else spc
