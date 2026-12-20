# SPDX-License-Identifier: GPL-3.0-only
"""Editable punctuation window with individually sourced Birth ME Code speakers."""
from dataclasses import replace

from .birth_format import U32, fail, strg
from .birth_per_call_roles import BirthPerCallArchive, BirthPerCallText, SOURCE_CALL_SITES
from .birth_punctuation_sites import PUNCTUATION_SITES
from .birth_shared_dialogue_roles import BirthSharedDialogueText
from .prefix_wire import require


FORMAT = 'vn_gamemaker_txtr:birth-vngen-per-call-punctuation'
ARCHIVE = 'vn_gamemaker_txtr:form-birth-vngen-per-call-punctuation'
VARIANT = 'form-gamemaker17-birth-vngen-per-call-punctuation-fixed-v1'
SLOT = 3798
KEY = f'strg-{SLOT:05d}'
PUNCTUATION = frozenset('.!?')


def valid(value):
    return type(value) is str and 1 <= len(value) <= 3 and set(value) <= PUNCTUATION


class PhysicalText(BirthSharedDialogueText):
    def parse(self, raw, config):
        source = super().parse(raw, config)
        matching = [unit for unit in source.units if unit.key == KEY]
        if len(matching) != 1 or not valid(matching[0].source) or matching[0].speaker is not None:
            fail('layout', 'Birth ME Code punctuation window or role changed')
        return source

    def render(self, document, replacements, config):
        if KEY not in replacements:
            return super().render(document, replacements, config)
        value = replacements[KEY]
        if not valid(value):
            fail('literal', 'The short punctuation window supports one to three ASCII punctuation characters')
        ordinary = {key: text for key, text in replacements.items() if key != KEY}
        rendered = bytearray(super().render(document, ordinary, config))
        unit, = [unit for unit in document.units if unit.key == KEY]
        offset, capacity = document.state[1][unit.order]
        if capacity != 3:
            fail('layout', 'Unexpected Birth ME Code punctuation byte capacity')
        U32.pack_into(rendered, offset, len(value))
        rendered[offset + 4:offset + 8] = value.encode('ascii').ljust(4, b'\0')
        result = bytes(rendered)
        self.parse(result, config)
        return result


class BirthPunctuationText(BirthPerCallText):
    format_id = FORMAT

    def __init__(self):
        super().__init__(PhysicalText(), SOURCE_CALL_SITES | {str(SLOT): PUNCTUATION_SITES})

    def project(self, original):
        view, aliases = super().project(original)
        return replace(view, format_id=self.format_id), aliases


class BirthPunctuationArchive(BirthPerCallArchive):
    codec_id = ARCHIVE
    native_variant = VARIANT

    def __init__(self, checkpoint=lambda: None):
        super().__init__(checkpoint)
        self.text = BirthPunctuationText()

    def qualify_text(self, strings, string_base, code, code_base, functions):
        ordinary = super().qualify_text(strings, string_base, code, code_base, functions)
        table = strg(strings, string_base)
        start, end, value = table[SLOT]
        require(valid(value) and end - start - 5 == 3 and all(slot != SLOT for slot, _, _ in ordinary),
                'layout', 'Birth ME Code punctuation storage or native projection changed')
        return tuple(sorted((*ordinary, (SLOT, 3, None))))
