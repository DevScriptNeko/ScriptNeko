# SPDX-License-Identifier: GPL-3.0-only
"""Exact Kanon locale projections with chapter titles and protected ruby."""

from .kanon_title import ruby_editable, title_document
from .voice_dialogue import LucaVoiceDialogue
from .voice_story import LucaVoiceStory


class KanonDialogue(LucaVoiceDialogue):
    editions = ('kanon',)

    def __init__(self, suffix, language):
        super().__init__()
        self.format_id = 'vn_luca:kanon-title-ruby-dialogue-' + suffix
        self.variant = 'kanon-native-title-ruby-dialogue-v1-' + suffix
        self.language = language
        if language == 'jp':
            self.editable = ruby_editable

    def parse_special(self, raw, native):
        return title_document(self.format_id, raw, native, self.language)


class KanonStory(LucaVoiceStory):
    editions = ('kanon',)

    def __init__(self, suffix, source_locale, language):
        super().__init__()
        self.codec_id = 'vn_luca:kanon-title-ruby-story-' + suffix
        self.variant = 'kanon-native-title-ruby-story-v1-' + suffix
        self.source_locale = source_locale
        self.dialogue = KanonDialogue(suffix, language)

    def document_codec(self):
        return self.dialogue

    @staticmethod
    def project_name(name):
        return name + '.kanscript'


LOCALES = (('en', 'en', 'en'), ('ja', 'ja', 'jp'), ('zh', 'zh-Hans', 'cn'))
