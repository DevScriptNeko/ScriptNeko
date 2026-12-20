# SPDX-License-Identifier: GPL-3.0-only
from .raster import MagicFirstRaster
from .bounded_literals import CompleteScriptLiterals,TimedSubtitleLiterals

from .authored_voices import AuthoredQuoteVoiceRoles
from .onnanoko import AuthoredQuoteOnnaNoKo
from .exact_himeko_cue import ExactHimekoCue
from .bilingual_actor_cues import ExactBilingualCues
from .exact_narrator_cues import ExactNarratorCues

from .bilingual_voiced import BilingualVoicedPassages

from .series import QualifiedVoiceSeries

def setup(context):
 context.register_format(QualifiedVoiceSeries())
 context.register_format(BilingualVoicedPassages())
 context.register_image_codec(MagicFirstRaster())
 context.register_format(CompleteScriptLiterals())
 context.register_format(TimedSubtitleLiterals())
 context.register_format(AuthoredQuoteVoiceRoles())
 context.register_format(AuthoredQuoteOnnaNoKo())
 context.register_format(ExactHimekoCue())
 context.register_format(ExactBilingualCues())
 context.register_format(ExactNarratorCues())
