# SPDX-License-Identifier: GPL-3.0-only
"""Bounded fixed-row display strings in installed Psychedelica databases.

Only pointer fields witnessed in both native files are exposed. The rest of
each record and all resource identifiers remain opaque and byte exact.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from struct import pack_into, unpack_from

from scriptneko.sdk import Document, FormatError, Unit

from .codec import layout, CONTROL


# index: (record byte width, display-string pointer offsets, resource pointer offsets)
SCHEMAS = {
    4: {2: (84, (0,), (4,)), 3: (16, (0,), (4,)),
        7: (12, (8,), ()), 8: (12, (0, 4), ()),
        9: (120, (96, 100, 104, 108, 112), (116,))},
    7: {2: (84, (0,), (4,)), 3: (16, (0,), (4,)),
        7: (12, (8,), ()), 8: (12, (0, 4), ()),
        9: (152, (128, 132, 136, 140, 144), (148,)),
        10: (12, (8,), ()), 11: (24, (16, 20), ()),
        13: (20, (8,), (4,)), 14: (28, (24,), (20,))},
}


@dataclass(frozen=True)
class DisplayState:
    slots: tuple[tuple[int, int, str, int], ...]
    blocks: tuple[tuple[int, int, int], ...]


def parse_slots(raw: bytes, version: int) -> DisplayState:
    base = layout(raw, version)
    schemas = SCHEMAS[version]
    slots = []
    for ordinal, (index, start, end) in enumerate(base.blocks):
        if index not in schemas:
            continue
        stride, display, resources = schemas[index]
        if (end - start) % stride:
            raise FormatError('variant', f'Database block {index} record width differs')
        pool_end = base.blocks[ordinal + 1][1] if ordinal + 1 < len(base.blocks) else len(raw)
        for row in range((end - start) // stride):
            for offset in display + resources:
                slot = start + row * stride + offset
                pointer = unpack_from('<I', raw, slot)[0]
                # Native pointers are absolute. An edit appends a replacement
                # after the final original block while preserving all offsets.
                if not end <= pointer < len(raw) or (offset in resources and pointer >= pool_end):
                    raise FormatError('bounds', f'Database block {index} pointer outside qualified range')
                stop = raw.find(b'\0', pointer, len(raw) if offset in display else pool_end)
                if stop < 0 or stop - pointer > 16384:
                    raise FormatError('bounds', f'Database block {index} unterminated string')
                try:
                    value = raw[pointer:stop].decode('utf8')
                except UnicodeError as error:
                    raise FormatError('encoding', f'Database block {index} invalid UTF-8') from error
                if not value:
                    raise FormatError('variant', f'Database block {index} empty pointer string')
                if offset in display:
                    slots.append((slot, pointer, value, index))
    return DisplayState(tuple(slots), base.blocks)


class DisplayText:
    api_version = 1
    version = '1.0.0'

    def __init__(self, engine_version: int):
        self.engine_version = engine_version
        self.format_id = f'vn_psychedelica_database:display-text-v{engine_version}'
        self.config = {'variant': f'psychedelica-database-v{engine_version}-display-text-v1'}

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != self.config:
            raise FormatError('config', 'Select installed database display-text variant')

    def parse(self, raw, config):
        self.validate_config(config)
        state = parse_slots(raw, self.engine_version)
        units = tuple(Unit(f'display-{index}-{slot:08x}', value, order=i)
                      for i, (slot, _, value, index) in enumerate(state.slots))
        return Document(self.format_id, raw, units, state)

    def render(self, document, replacements, config):
        self.validate_config(config)
        if type(document) is not Document or document.format_id != self.format_id or not isinstance(replacements, Mapping):
            raise FormatError('contract', 'Expected display-text source and replacements')
        baseline = self.parse(document.raw, config)
        if document != baseline or set(replacements) - {u.key for u in baseline.units}:
            raise FormatError('snapshot', 'Display-text snapshot or unit key differs')
        output = bytearray(document.raw)
        for unit, (slot, _, source, _) in zip(baseline.units, baseline.state.slots):
            target = replacements.get(unit.key, source)
            if target == source:
                continue
            if type(target) is not str or not target or len(target) > 16384 or CONTROL.findall(target) != CONTROL.findall(source):
                raise FormatError('literal', 'Changed display text must preserve controls')
            encoded = target.encode('utf8')
            pack_into('<I', output, slot, len(output))
            output.extend(encoded + b'\0')
        if len(output) == len(document.raw):
            return document.raw
        output.extend(b'\0' * ((-len(output)) & 15))
        result = bytes(output)
        fresh = self.parse(result, config)
        if [(u.key, u.source) for u in fresh.units] != [(u.key, replacements.get(u.key, u.source)) for u in baseline.units]:
            raise FormatError('verify', 'Fresh display-text readback differs')
        return result
