# SPDX-License-Identifier: GPL-3.0-only
"""Cumulative Birth fixed-window layout for verified drawn UI literals."""
from hashlib import sha256

from .birth_format import HEADER, fail, strg
from .birth_punctuation_codec import BirthPunctuationArchive, BirthPunctuationText, PhysicalText
from .birth_ui_display_sites import RESERVED, SHARED_800_RANGES, UI_CAPACITIES, VARI_SHA
from .prefix_wire import require


FORMAT = 'vn_gamemaker_txtr:birth-vngen-per-call-punctuation-and-ui'
ARCHIVE = 'vn_gamemaker_txtr:form-birth-vngen-per-call-punctuation-and-ui'
VARIANT = 'form-gamemaker17-birth-vngen-per-call-punctuation-and-ui-fixed-v1'


class PhysicalDisplayText(PhysicalText):
    def parse(self, raw, config):
        source = super().parse(raw, config)
        _, address, _, _ = HEADER.unpack_from(raw)
        table = strg(raw[source.state[0]:], address)
        existing = {unit.key: (unit, slot[1]) for unit, slot in zip(source.units, source.state[1], strict=True)}
        for field, (variable, expected_size) in UI_CAPACITIES.items():
            key = f'strg-{field:05d}'
            if key not in existing:
                fail('layout', 'A verified native display window is missing')
            line, size = existing[key]
            if size != expected_size or line.speaker is not None:
                fail('layout', 'A native UI window changed size or gained a speaker')
            compared = RESERVED.get(variable, ())
            if line.source.casefold() in {table[slot][2].casefold() for slot in compared}:
                fail('control', 'The display text duplicates a protected gameplay comparison')
        return source


class BirthDisplayText(BirthPunctuationText):
    format_id = FORMAT

    def __init__(self):
        super().__init__()
        self.base = PhysicalDisplayText()


class BirthDisplayArchive(BirthPunctuationArchive):
    codec_id = ARCHIVE
    native_variant = VARIANT

    def __init__(self, checkpoint=lambda: None):
        super().__init__(checkpoint)
        self.text = BirthDisplayText()

    def inspect_private(self, private, size, digest):
        index, projection = super().inspect_private(private, size, digest)
        chains = [(start, stop) for tag, _, start, stop in index.state.native.state.chunks if tag == 'VARI']
        require(len(chains) == 1, 'layout', 'The Birth native variable chain is ambiguous')
        start, stop = chains[0]
        require(0 < stop - start <= 1024**2, 'layout', 'Unexpected variable chain size')
        body = self.base._read(private, start, stop - start, size)
        require(sha256(body).hexdigest() == VARI_SHA, 'layout', 'The Birth native variable chain changed')
        return index, projection

    def qualify_text(self, strings, string_base, code, code_base, functions):
        ordinary = super().qualify_text(strings, string_base, code, code_base, functions)
        table = strg(strings, string_base)
        if 800 in UI_CAPACITIES:
            require(len(SHARED_800_RANGES) == 2, 'layout', 'Both native STRG 800 use sites are required')
            for position, extent, expected in SHARED_800_RANGES:
                relative = position - code_base
                require(0 <= relative < relative + extent <= len(code)
                        and sha256(code[relative:relative + extent]).hexdigest() == expected,
                        'layout', 'A shared puzzle hint or settings text operand changed')
        else:
            require(not SHARED_800_RANGES, 'layout', 'Unexpected shared display guards')
        require(not UI_CAPACITIES.keys() & {slot for slot, _, _ in ordinary},
                'layout', 'A Birth UI slot overlaps an existing translation window')
        added = []
        for slot, (_, capacity) in UI_CAPACITIES.items():
            start, end, _ = table[slot]
            require(end - start - 5 == capacity, 'layout', 'A Birth UI window changed capacity')
            added.append((slot, capacity, None))
        return tuple(sorted((*ordinary, *added)))
