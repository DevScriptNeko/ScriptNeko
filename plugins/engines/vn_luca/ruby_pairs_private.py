# SPDX-License-Identifier: GPL-3.0-only
"""Private proof codec for the witnessed Kanon Japanese ruby payload roles."""

from functools import partial
from unicodedata import name

from .kanon_speakers import KanonSpeakerDialogue, KanonSpeakerStory, preserve_speaker
from .kanon_title import RUBY, _outside
from .loopers_dialogue import editable


def witnessed_roles(base, reading):
    return (bool(base) and bool(reading)
            and all(name(char,'').startswith('CJK UNIFIED IDEOGRAPH-') for char in base)
            and all(name(char,'').startswith('HIRAGANA LETTER ') for char in reading))


def paired_text(source, target):
    if type(target) is not str:
        return False
    original = list(RUBY.finditer(source))
    converted = list(RUBY.finditer(target))
    if not original and not converted:
        return editable(source,target)
    if len(original)!=len(converted):
        return False
    if not all(witnessed_roles(*old.groups()) and witnessed_roles(*new.groups())
               and ((old[1]!=new[1])==(old[2]!=new[2])) for old,new in zip(original,converted,strict=True)):
        return False
    outside = zip(_outside(source,original),_outside(target,converted),strict=True)
    return all((not old and not new) or (not any(marker in old or marker in new for marker in ('$[','$/','$]'))
                                         and editable(old,new)) for old,new in outside)


class KanonPairedRubyDialogue(KanonSpeakerDialogue):
    def __init__(self):
        super().__init__('ja','jp')
        self.format_id = 'vn_luca:kanon-paired-ruby-dialogue-ja-private'
        self.variant = 'kanon-native-paired-ruby-dialogue-v1-ja-private'
        self.editable = partial(preserve_speaker,paired_text)


class KanonPairedRubyStory(KanonSpeakerStory):
    def __init__(self):
        super().__init__('ja','ja','jp')
        self.codec_id = 'vn_luca:kanon-paired-ruby-story-ja-private'
        self.variant = 'kanon-native-paired-ruby-story-v1-ja-private'
        self.dialogue = KanonPairedRubyDialogue()
