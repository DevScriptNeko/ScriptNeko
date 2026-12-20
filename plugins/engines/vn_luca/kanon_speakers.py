# SPDX-License-Identifier: GPL-3.0-only
"""Native Kanon speaker prefixes. Character attribution does not rewrite text."""

from dataclasses import replace
from functools import partial
import re

from .kanon_story import KanonDialogue, KanonStory
from .kanon_title import ruby_editable
from .loopers_dialogue import MESSAGE, U16
from .script import _record_fields
from .voice_dialogue import LucaVoiceDialogue, split_project

SPEAKER_PREFIX = re.compile(r"^@([^@\r\n$\\<>\[\]%]{1,32})@")


def preserve_speaker(validator, original, translated):
    if type(translated) is not str:
        return False
    prefix = SPEAKER_PREFIX.match(original)
    if prefix is None:
        return "@" not in original and "@" not in translated and validator(original, translated)
    end = prefix.end()
    return (
        translated.startswith(prefix.group())
        and "@" not in original[end:]
        and "@" not in translated[end:]
        and validator(original[end:], translated[end:])
    )


class KanonSpeakerDialogue(KanonDialogue):
    def __init__(self, suffix, language):
        super().__init__(suffix, language)
        self.format_id = "vn_luca:kanon-speaker-dialogue-" + suffix
        self.variant = "kanon-native-speaker-dialogue-v1-" + suffix
        validator = ruby_editable if language == "jp" else LucaVoiceDialogue.editable
        self.editable = partial(preserve_speaker, validator)

    def parse(self, raw, config):
        document = super().parse(raw, config)
        _, voice_data, native = split_project(raw)
        # The base parser has already validated all 45 strings and the mask table.
        roster = tuple(name.decode("utf8") for name in voice_data[8:].split(b"\0", 45)[1:45:3] if name)
        rows = document.state[0]
        return replace(document, units=tuple(
            self._speaker_for(unit, rows[unit.order], native, roster)
            for unit in document.units
        ))

    @staticmethod
    def _speaker_for(unit, row, native, roster):
        if row.opcode != MESSAGE or unit.speaker or U16.unpack_from(native, row.params)[0]:
            return unit
        fields = _record_fields(native, row.params, row.stop, MESSAGE)
        markers = tuple(SPEAKER_PREFIX.match(field[-1]) for field in fields)
        if len(markers) != 3 or not all(markers):
            return unit
        name = markers[1][1]
        matches = tuple(label for label in roster if name in label.split())
        return replace(unit, speaker=matches[0] if len(matches) == 1 else name)


class KanonSpeakerStory(KanonStory):
    def __init__(self, suffix, source_locale, language):
        super().__init__(suffix, source_locale, language)
        self.codec_id = "vn_luca:kanon-speaker-story-" + suffix
        self.variant = "kanon-native-speaker-story-v1-" + suffix
        self.dialogue = KanonSpeakerDialogue(suffix, language)
