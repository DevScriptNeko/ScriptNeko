# SPDX-License-Identifier: GPL-3.0-only
"""Preserve native roster names and fill unvoiced LUNARiA English labels."""
from dataclasses import replace

from .loopers_dialogue import MESSAGE, editable
from .lunaria_locales import segments
from .lunaria_story import LunariaDialogue, LunariaStory, _COLORED_SPEAKER

FORMAT_ID = 'vn_luca:lunaria-english-authored-dialogue'
FORMAT_VARIANT = 'lunaria-native-english-authored-dialogue-v1'
PACKAGE_ID = 'vn_luca:lunaria-english-authored-story'
PACKAGE_VARIANT = 'lunaria-native-english-authored-story-v1'


class LunariaEnglishAuthoredDialogue(LunariaDialogue):
    format_id = FORMAT_ID
    variant = FORMAT_VARIANT

    def parse(self, raw, config):
        original = super().parse(raw, config)
        rows = original.state[0]
        units = []
        for unit in original.units:
            if unit.speaker is None and rows[unit.order].opcode == MESSAGE:
                controls, _literal = segments(unit.source, False)
                prefix = controls[0]
                if prefix:
                    name = prefix.split('@', 2)[1]
                    if name.isprintable() and any(character.isalpha() for character in name):
                        unit = replace(unit, speaker=name)
            units.append(unit)
        return replace(original, units=tuple(units))

    @staticmethod
    def editable(source, target):
        if type(target) is not str or not target:
            return False
        if _COLORED_SPEAKER.fullmatch(source):
            return LunariaDialogue.editable(source,target)
        before, literals = segments(source, False)
        after, translated = segments(target, False)
        return before == after and all(
            bool(a) == bool(b) and '@' not in a and '@' not in b and (not a or editable(a, b))
            for a, b in zip(literals, translated, strict=True)
        )


class LunariaEnglishAuthoredStory(LunariaStory):
    codec_id = PACKAGE_ID
    variant = PACKAGE_VARIANT

    def document_codec(self):
        return LunariaEnglishAuthoredDialogue()
