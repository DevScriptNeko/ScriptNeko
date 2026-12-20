# SPDX-License-Identifier: GPL-3.0-only
"""Editable compared captions with the original native NEQ identity relation."""
from hashlib import sha256

from .birth_format import HEADER, fail, strg
from .birth_keyboard_identity import mismatch
from .birth_keyboard_comparison_sites import ASSIGNED, COMPARED, COMPARE_GUARDS, IMMUTABLE
from .birth_ui_display_codec import BirthDisplayArchive, BirthDisplayText, PhysicalDisplayText
from .prefix_wire import require


FORMAT = 'vn_gamemaker_txtr:birth-vngen-per-call-ui-keyboard-identity'
ARCHIVE = 'vn_gamemaker_txtr:form-birth-vngen-per-call-ui-keyboard-identity'
VARIANT = 'form-gamemaker17-birth-vngen-per-call-ui-keyboard-identity-fixed-v1'


class PhysicalKeyboardText(PhysicalDisplayText):
    def parse(self, raw, config):
        source = super().parse(raw, config)
        _, address, _, _ = HEADER.unpack_from(raw)
        table = strg(raw[source.state[0]:], address)
        values = {slot: table[slot][2] for slot in ASSIGNED}
        for slot, digest in IMMUTABLE.items():
            if sha256(values[slot].encode('utf-8')).hexdigest() != digest:
                fail('control', 'A protected keyboard identity changed')
        units = {unit.key: (unit, native[1]) for unit, native in zip(source.units, source.state[1], strict=True)}
        for slot, expected in COMPARED.items():
            key = f'strg-{slot:05d}'
            if key not in units or units[key][0].speaker is not None or units[key][1] != expected:
                fail('layout', 'A verified keyboard comparison window is missing or changed')
        collision = mismatch(values, COMPARED)
        if collision is not None:
            producer, operand = collision
            fail('control', f'Keyboard messages in native slots {producer} and {operand} must remain distinct')
        return source


class BirthKeyboardComparisonText(BirthDisplayText):
    format_id = FORMAT

    def __init__(self):
        super().__init__()
        self.base = PhysicalKeyboardText()


class BirthKeyboardComparisonArchive(BirthDisplayArchive):
    codec_id = ARCHIVE
    native_variant = VARIANT

    def __init__(self, checkpoint=lambda: None):
        super().__init__(checkpoint)
        self.text = BirthKeyboardComparisonText()

    def qualify_text(self, strings, string_base, code, code_base, functions):
        ordinary = super().qualify_text(strings, string_base, code, code_base, functions)
        table = strg(strings, string_base)
        require(not COMPARED.keys() & {slot for slot, _, _ in ordinary}, 'layout',
                'The keyboard comparison overlaps an existing translation window')
        for position, extent, expected in COMPARE_GUARDS:
            offset = position - code_base
            require(0 <= offset < offset + extent <= len(code)
                    and sha256(code[offset:offset + extent]).hexdigest() == expected,
                    'layout', 'A keyboard assignment or native comparison operand changed')
        added = []
        for slot, capacity in COMPARED.items():
            start, end, _ = table[slot]
            require(end - start - 5 == capacity, 'layout', 'A keyboard comparison window changed capacity')
            added.append((slot, capacity, None))
        return tuple(sorted((*ordinary, *added)))
