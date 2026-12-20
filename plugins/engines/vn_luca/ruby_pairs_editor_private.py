# SPDX-License-Identifier: GPL-3.0-only
"""Private editor diagnostic for the staged Japanese paired-ruby recipe."""

from .kanon_title import RUBY
from scriptneko.sdk import FormatError

from .ruby_pairs_private import KanonPairedRubyDialogue, KanonPairedRubyStory


class KanonRubyEditorDialogue(KanonPairedRubyDialogue):
    def render(self, document, translations, config):
        try:
            return super().render(document,translations,config)
        except FormatError as error:
            if error.diagnostic.code!='control':
                raise
            for unit in document.units:
                value = translations.get(unit.key)
                if value is not None and RUBY.search(unit.source) and not self.editable(unit.source,value):
                    raise FormatError('control', 'Keep each $[base$/reading$] group in place. Change the Han base '
                                      'and its Hiragana reading together, or keep the pair unchanged.',unit.key) from error
            raise


class KanonRubyEditorStory(KanonPairedRubyStory):
    def __init__(self):
        super().__init__()
        self.dialogue = KanonRubyEditorDialogue()
