# SPDX-License-Identifier: GPL-3.0-only
"""Cumulative fixed-window editing for Birth's compared flowchart labels."""
from hashlib import sha256

from .birth_format import HEADER, fail, strg
from .birth_flowchart_comparison_sites import CAPACITIES, CODE_SHA, FIXED_SHA, MATRIX, TITLE_SLOTS
from .birth_flowchart_identity import IMMUTABLE, OPERANDS, matrix_signature, signature
from .birth_keyboard_comparison_codec import BirthKeyboardComparisonArchive, BirthKeyboardComparisonText, PhysicalKeyboardText
from .prefix_wire import require


FORMAT = 'vn_gamemaker_txtr:birth-vngen-per-call-ui-and-flowchart-identity'
ARCHIVE = 'vn_gamemaker_txtr:form-birth-vngen-per-call-ui-and-flowchart-identity'
VARIANT = 'form-gamemaker17-birth-vngen-per-call-ui-and-flowchart-identity-fixed-v1'


class PhysicalFlowchartText(PhysicalKeyboardText):
    def parse(self, raw, config):
        source = super().parse(raw, config)
        _, address, _, _ = HEADER.unpack_from(raw)
        table = strg(raw[source.state[0]:], address)
        values = {slot: table[slot][2] for slot in OPERANDS | set(TITLE_SLOTS)}
        if signature(values, (*IMMUTABLE, *TITLE_SLOTS)) != FIXED_SHA:
            fail('control', 'A protected flowchart caption or title changed')
        units = {unit.key: (unit.speaker, native[1]) for unit, native in zip(source.units, source.state[1], strict=True)}
        for slot, capacity in CAPACITIES.items():
            if units.get(f'strg-{slot:05d}') != (None, capacity):
                fail('layout', 'A verified flowchart label window is missing or changed')
        if matrix_signature(values, TITLE_SLOTS) != MATRIX:
            fail('control', 'The proposed flowchart labels change a native text comparison')
        return source


class BirthFlowchartComparisonText(BirthKeyboardComparisonText):
    format_id = FORMAT

    def __init__(self):
        super().__init__()
        self.base = PhysicalFlowchartText()


class BirthFlowchartComparisonArchive(BirthKeyboardComparisonArchive):
    codec_id = ARCHIVE
    native_variant = VARIANT

    def __init__(self, checkpoint=lambda: None):
        super().__init__(checkpoint)
        self.text = BirthFlowchartComparisonText()

    def qualify_text(self, strings, string_base, code, code_base, functions):
        ordinary = super().qualify_text(strings, string_base, code, code_base, functions)
        require(sha256(code).hexdigest() == CODE_SHA, 'layout', 'The verified flowchart instructions changed')
        require(not (set(CAPACITIES) | set(TITLE_SLOTS)) & {slot for slot, _, _ in ordinary},
                'layout', 'A flowchart label or title overlaps an existing translation window')
        table = strg(strings, string_base)
        added = []
        for slot, capacity in CAPACITIES.items():
            start, end, _ = table[slot]
            require(end - start - 5 == capacity, 'layout', 'A flowchart label window changed capacity')
            added.append((slot, capacity, None))
        return tuple(sorted((*ordinary, *added)))
