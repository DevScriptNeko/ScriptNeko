# SPDX-License-Identifier: GPL-3.0-only
"""LUNARiA English scenario transport with immutable speaker and color controls."""

import re

from .voice_dialogue import LucaVoiceDialogue
from .voice_story import LucaVoiceStory


_COLORED_SPEAKER = re.compile(
    r'(?P<prefix>@[^@$\\\r\n]{1,32}@\$S(?:040|056))(?P<body>[^@]+)\$S000',
    re.DOTALL,
)


class LunariaDialogue(LucaVoiceDialogue):
    format_id = 'vn_luca:lunaria-tagged-dialogue-en'
    variant = 'lunaria-native-tagged-dialogue-v1-en'
    editions = ('lunaria',)

    @staticmethod
    def editable(source, target):
        if type(target) is not str:
            return False
        original = _COLORED_SPEAKER.fullmatch(source)
        translated = _COLORED_SPEAKER.fullmatch(target)
        if original is None:
            return translated is None and LucaVoiceDialogue.editable(source, target)
        return (
            translated is not None
            and original['prefix'] == translated['prefix']
            and LucaVoiceDialogue.editable(original['body'], translated['body'])
        )


class LunariaStory(LucaVoiceStory):
    codec_id = 'vn_luca:lunaria-tagged-story-en'
    variant = 'lunaria-native-tagged-story-v1-en'
    editions = ('lunaria',)

    def document_codec(self):
        return LunariaDialogue()

    @staticmethod
    def project_name(name):
        return name + '.lunariascript'
