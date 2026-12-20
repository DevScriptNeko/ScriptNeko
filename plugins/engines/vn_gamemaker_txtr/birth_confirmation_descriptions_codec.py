# SPDX-License-Identifier: GPL-3.0-only
"""Expose display-only Birth flowchart descriptions without editing their title sentinels."""
from hashlib import sha256

from .birth_extended_ui_codec import BirthExtendedUiArchive, BirthExtendedUiText, PhysicalExtendedUiText
from .birth_confirmation_descriptions_sites import CAPACITIES, CODE_WINDOWS
from .birth_format import fail, strg
from .prefix_wire import require


FORMAT = 'vn_gamemaker_txtr:birth-vngen-per-call-confirmation-descriptions'
ARCHIVE = 'vn_gamemaker_txtr:form-birth-vngen-per-call-confirmation-descriptions'
VARIANT = 'form-gamemaker17-birth-vngen-per-call-confirmation-descriptions-fixed-v1'


class PhysicalConfirmationText(PhysicalExtendedUiText):
    def parse(self, raw, config):
        source = super().parse(raw, config)
        units = {unit.key: (unit.speaker, native[1]) for unit, native in zip(source.units, source.state[1], strict=True)}
        for slot, capacity in CAPACITIES.items():
            if units.get(f'strg-{slot:05d}') != (None, capacity):
                fail('layout', 'A verified flowchart description window is missing or changed')
        return source


class BirthConfirmationDescriptionsText(BirthExtendedUiText):
    format_id = FORMAT

    def __init__(self):
        super().__init__()
        self.base = PhysicalConfirmationText()


class BirthConfirmationDescriptionsArchive(BirthExtendedUiArchive):
    codec_id = ARCHIVE
    native_variant = VARIANT

    def __init__(self, checkpoint=lambda: None):
        super().__init__(checkpoint)
        self.text = BirthConfirmationDescriptionsText()

    def qualify_text(self, strings, string_base, code, code_base, functions):
        existing = super().qualify_text(strings, string_base, code, code_base, functions)
        require(not CAPACITIES.keys() & {slot for slot, _, _ in existing},
                'layout', 'A flowchart description overlaps an existing translation window')
        for position, extent, expected in CODE_WINDOWS:
            offset = position - code_base
            require(0 <= offset < offset + extent <= len(code)
                    and sha256(code[offset:offset+extent]).hexdigest() == expected,
                    'layout', 'A verified flowchart description assignment or renderer changed')
        table = strg(strings, string_base)
        added = []
        for slot, capacity in CAPACITIES.items():
            start, end, _ = table[slot]
            require(end - start - 5 == capacity, 'layout', 'A flowchart description changed native capacity')
            added.append((slot, capacity, None))
        return tuple(sorted((*existing, *added)))
