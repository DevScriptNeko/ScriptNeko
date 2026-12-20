# SPDX-License-Identifier: GPL-3.0-only
"""Exact supplemental keyboard display fields for Birth ME Code."""

from dataclasses import replace

from scriptneko.sdk import FormatError

from .birth_choice_captions import BirthChoiceCaptions
from .birth_format import BirthVngen, HEADER, strg


TITLE_IDS = (3705, 5344, 6376, 6378, 7185, 7431, 8315, 8818, 8819, 9923, 9927, 11840)
TITLE_KEYS = frozenset(f'strg-{identity:05d}' for identity in TITLE_IDS)
RESET_ID = 366


class BirthKeyboardTitleText(BirthVngen):
    format_id = 'vn_gamemaker_txtr:birth-vngen-keyboard-titles'

    def parse(self, raw, config):
        document = super().parse(raw, config)
        by_title = {unit.key: unit for unit in document.units if unit.key in TITLE_KEYS}
        if by_title.keys() != TITLE_KEYS or any(unit.speaker for unit in by_title.values()):
            raise FormatError('layout', 'Birth ME Code keyboard title projection differs from its fixed scope')
        _, address, _, _ = HEADER.unpack_from(raw)
        reset = strg(raw[document.state[0]:], address)[RESET_ID][2]
        used = {reset.casefold(): f'keyboard reset STRG {RESET_ID}'}
        for identity in TITLE_IDS:
            unit = by_title[f'strg-{identity:05d}']
            value = unit.source.casefold()
            if value in used:
                raise FormatError('control', f'Keyboard title STRG {identity} duplicates {used[value]}')
            used[value] = f'STRG {identity}'
        return replace(document, format_id=self.format_id)

    def render(self, document, replacements, config):
        output = super().render(document, replacements, config)
        self.parse(output, config)
        return output


class BirthKeyboardTitles(BirthChoiceCaptions):
    codec_id = 'vn_gamemaker_txtr:form-birth-vngen-keyboard-titles'
    native_variant = 'form-gamemaker17-birth-vngen-keyboard-titles-fixed-v1'
    _draw_strings = tuple(sorted((*BirthChoiceCaptions._draw_strings, *TITLE_IDS)))

    def __init__(self, checkpoint=lambda: None):
        super().__init__(checkpoint)
        self.text = BirthKeyboardTitleText()
