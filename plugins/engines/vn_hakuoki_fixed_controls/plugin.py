# SPDX-License-Identifier: GPL-3.0-only
from .dialogue import FixedControlDialogue
from .edo_display_labels import EdoDisplayLabels, qualified_records

from .kyoto_source_labels import KyotoSourceLabels

from .protagonist_labels import EdoProtagonistLabels, KyotoProtagonistLabels
from .edo_numbered_labels import EdoNumberedLabels
from .edo_audio_collision_label import EdoAudioCollisionLabel
from .kyoto_singleton_roster import KyotoSingletonRosterLabels


from .punctuation_dialogue import EnglishStoryPunctuation


from .quote_interiors import EdoQuoteInteriors


def setup(context):
    context.register_format(FixedControlDialogue())
    context.register_format(EdoDisplayLabels(qualified_records()))
    context.register_format(KyotoSourceLabels())
    context.register_format(EdoProtagonistLabels(qualified_records()))
    context.register_format(EdoNumberedLabels(qualified_records()))
    context.register_format(EdoAudioCollisionLabel(qualified_records()))
    context.register_format(KyotoProtagonistLabels())
    context.register_format(KyotoSingletonRosterLabels())
    context.register_format(EnglishStoryPunctuation())
    context.register_format(EdoQuoteInteriors())
    from .kyoto_punctuation_roles import KyotoPunctuationLabels
    context.register_format(KyotoPunctuationLabels())
    from .kyoto_branches import KyotoInlineBranchText
    context.register_format(KyotoInlineBranchText())
