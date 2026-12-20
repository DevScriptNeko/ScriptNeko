# SPDX-License-Identifier: GPL-3.0-only
"""Independent opt-in LUNARiA Japanese and Simplified Chinese draft adapters."""

import re
from dataclasses import replace

from .loopers_dialogue import MESSAGE, editable

from .lunaria_story import LunariaDialogue, LunariaStory, _COLORED_SPEAKER


_PLAIN_SPEAKER = re.compile(r'(?P<prefix>@[^@$\\\r\n]{1,32}@)(?P<body>[^@]+)', re.DOTALL)
_RUBY = re.compile(r'\$\[(?:\$b)?[^$\r\n]+\$/[^$\r\n]+\$\]')
LOCALES = {'ja': 'jp', 'zh-Hans': 'cn'}


def segments(value, ruby):
    speaker = _COLORED_SPEAKER.fullmatch(value) or _PLAIN_SPEAKER.fullmatch(value)
    prefix = speaker['prefix'] if speaker else ''
    suffix = '$S000' if speaker and speaker.end('body') != len(value) else ''
    body = speaker['body'] if speaker else value
    markers = [prefix, suffix]
    plain, previous = [], 0
    if ruby:
        for marker in _RUBY.finditer(body):
            markers.append(marker.group())
            plain.append(body[previous:marker.start()])
            previous = marker.end()
    plain.append(body[previous:])
    return markers, plain


class LunariaLocaleDialogue(LunariaDialogue):
    def __init__(self, locale):
        super().__init__()
        self.language = LOCALES[locale]
        self.format_id = 'vn_luca:lunaria-tagged-dialogue-' + locale.lower()
        self.variant = 'lunaria-native-tagged-dialogue-v1-' + locale.lower()

    def parse(self, raw, config):
        original = super().parse(raw, config)
        records = original.state[0]
        units = []
        for unit in original.units:
            if unit.speaker is None and records[unit.order].opcode == MESSAGE:
                display = _PLAIN_SPEAKER.fullmatch(unit.source)
                label = display['prefix'][1:-1] if display else ''
                if label and label.isprintable():
                    unit = replace(unit, speaker=label)
            units.append(unit)
        return replace(original, units=tuple(units))

    def editable(self, source, target):
        if type(target) is not str:
            return False
        ruby = self.language == 'jp'
        old_controls, before = segments(source, ruby)
        new_controls, after = segments(target, ruby)
        return bool(target) and old_controls == new_controls and all(
            bool(a) == bool(b) and (not a or editable(a, b))
            for a, b in zip(before, after, strict=True)
        )


class LunariaLocaleStory(LunariaStory):
    def __init__(self, locale):
        super().__init__()
        self.source_locale = locale
        self.codec_id = 'vn_luca:lunaria-tagged-story-' + locale.lower()
        self.variant = 'lunaria-native-tagged-story-v1-' + locale.lower()
        self.dialogue = LunariaLocaleDialogue(locale)

    def document_codec(self):
        return self.dialogue
