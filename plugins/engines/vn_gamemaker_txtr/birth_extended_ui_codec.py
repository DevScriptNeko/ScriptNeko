# SPDX-License-Identifier: GPL-3.0-only
"""Edit verified rendered fields and exclusive flowchart captions for Birth ME Code."""
from string import ascii_letters

from .birth_format import HEADER, fail, strg
from .birth_flowchart_comparison_codec import BirthFlowchartComparisonArchive, BirthFlowchartComparisonText
from .birth_flowchart_comparison_sites import CAPACITIES as PREVIOUS_CAPACITIES, MATRIX, TITLE_SLOTS
from .birth_flowchart_identity import MUTABLE, OPERANDS, matrix_signature, signature
from .birth_keyboard_comparison_codec import PhysicalKeyboardText
from .birth_keyboard_identity import identity
from .birth_extended_ui_sites import CAPACITIES, FIXED_SHA, TITLE_LETTERS, TITLE_NUMBERS_SHA, TITLE_ORACLE, WRITABLE_TITLES
from .prefix_wire import require


FORMAT = 'vn_gamemaker_txtr:birth-vngen-per-call-extended-static-ui'
ARCHIVE = 'vn_gamemaker_txtr:form-birth-vngen-per-call-extended-static-ui'
VARIANT = 'form-gamemaker17-birth-vngen-per-call-extended-static-ui-fixed-v1'
TITLE_FIELDS = OPERANDS | set(TITLE_SLOTS) | {TITLE_ORACLE}
IMMUTABLE = tuple(sorted(TITLE_FIELDS - CAPACITIES.keys() - MUTABLE))


def letters(text):
    return ''.join(char for char in text if char in ascii_letters)


def numbers(text):
    return ''.join(char for char in text if '0' <= char <= '9')


def letter_predicates(values, titles, target):
    key = values[target]
    return tuple((letters(values[slot]) == key, identity(letters(values[slot])) == identity(key)) for slot in titles)


def number_sha(values, titles):
    return signature({slot: numbers(values[slot]) for slot in titles}, titles)


class PhysicalExtendedUiText(PhysicalKeyboardText):
    def parse(self, raw, config):
        source = super().parse(raw, config)
        _, address, _, _ = HEADER.unpack_from(raw)
        table = strg(raw[source.state[0]:], address)
        values = {slot: table[slot][2] for slot in TITLE_FIELDS}
        if signature(values, IMMUTABLE) != FIXED_SHA:
            fail('control', 'A protected flowchart caption or save key changed')
        units = {unit.key: (unit.speaker, native[1]) for unit, native in zip(source.units, source.state[1], strict=True)}
        for slot, capacity in (PREVIOUS_CAPACITIES | CAPACITIES).items():
            if units.get(f'strg-{slot:05d}') != (None, capacity):
                fail('layout', 'A verified Birth display window is missing or changed')
        if not all(values[slot].isascii() and values[slot].isprintable() for slot in WRITABLE_TITLES):
            fail('control', 'Flowchart node titles require printable ASCII in this native build')
        if number_sha(values, TITLE_SLOTS) != TITLE_NUMBERS_SHA:
            fail('control', 'A flowchart node title changes its source number sequence')
        if letter_predicates(values, TITLE_SLOTS, TITLE_ORACLE) != TITLE_LETTERS:
            fail('control', 'A flowchart node title changes the native title classification')
        if matrix_signature(values, TITLE_SLOTS) != MATRIX:
            fail('control', 'The proposed flowchart labels change a native text comparison')
        return source


class BirthExtendedUiText(BirthFlowchartComparisonText):
    format_id = FORMAT

    def __init__(self):
        super().__init__()
        self.base = PhysicalExtendedUiText()


class BirthExtendedUiArchive(BirthFlowchartComparisonArchive):
    codec_id = ARCHIVE
    native_variant = VARIANT

    def __init__(self, checkpoint=lambda: None):
        super().__init__(checkpoint)
        self.text = BirthExtendedUiText()

    def qualify_text(self, strings, string_base, code, code_base, functions):
        earlier = super().qualify_text(strings, string_base, code, code_base, functions)
        require(not CAPACITIES.keys() & {slot for slot, _, _ in earlier},
                'layout', 'A new Birth display slot overlaps an earlier translation window')
        table = strg(strings, string_base)
        added = []
        for slot, capacity in CAPACITIES.items():
            start, end, _ = table[slot]
            require(end - start - 5 == capacity, 'layout', 'A Birth display window changed capacity')
            added.append((slot, capacity, None))
        return tuple(sorted((*earlier, *added)))
