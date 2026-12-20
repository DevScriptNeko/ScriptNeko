# SPDX-License-Identifier: GPL-3.0-only

from .format import NoSleepTextFormat
from .linked_package import LinkedPackage
from .linked_text import LinkedText
from .paired_english_actors import ExactEnglishActors
from .english_ui_text import EnglishUiLinkedText, EnglishUiPackage
from .somnium2 import Somnium2LinkedPackage
from .somnium2_mixed import Somnium2MixedPackage, Somnium2MixedText
from .zero_map import ZeroStringMap
from .somnium2_literal_map import Somnium2LiteralMap
from .nosleep_controlled import NoSleepControlledMap, NoSleepControlledText, NoSleepControlledPackage


from .mental_locks import MentalLockText, MentalLockPackage


from .additional_labels import AdditionalText, AdditionalPackage


from .localized_labels import LocalizedText, LocalizedPackage


from .measured_labels import MeasuredText, MeasuredPackage


from .safe_roles import EnglishSafeText, EnglishSafePackage, LocalizedSafeText, LocalizedSafePackage


def setup(context):
    host = context.host
    check = (lambda: host.invocation.cancellation.check()) if host is not None else (lambda: None)
    context.register_format(NoSleepTextFormat())
    context.register_format(LinkedText())
    context.register_package_codec(LinkedPackage(check))
    context.register_package_codec(Somnium2LinkedPackage(check))
    context.register_format(ZeroStringMap())
    context.register_format(Somnium2MixedText())
    context.register_package_codec(Somnium2MixedPackage(check))
    context.register_format(Somnium2LiteralMap())
    from .somnium2_character_ids import CharacterIds
    context.register_format(CharacterIds())
    context.register_format(NoSleepControlledMap())
    context.register_format(NoSleepControlledText())
    context.register_package_codec(NoSleepControlledPackage(check))
    context.register_package_codec(ExactEnglishActors(check))
    context.register_format(EnglishUiLinkedText())
    context.register_package_codec(EnglishUiPackage(check))
    context.register_format(MentalLockText())
    context.register_package_codec(MentalLockPackage(check))
    context.register_format(AdditionalText())
    context.register_package_codec(AdditionalPackage(check))
    context.register_format(LocalizedText())
    context.register_package_codec(LocalizedPackage(check))
    context.register_format(MeasuredText())
    context.register_package_codec(MeasuredPackage(check))
    context.register_format(EnglishSafeText())
    context.register_package_codec(EnglishSafePackage(check))
    context.register_format(LocalizedSafeText())
    context.register_package_codec(LocalizedSafePackage(check))
    from .timeline_roles import EnglishTimeline, LocalizedTimeline
    context.register_package_codec(EnglishTimeline(check))
    context.register_package_codec(LocalizedTimeline(check))
    from .optional_e4 import EnglishChoicePackage, LocalizedChoicePackage, EnglishChoices, LocalizedChoices
    context.register_format(EnglishChoices())
    context.register_format(LocalizedChoices())
    context.register_package_codec(EnglishChoicePackage(check))
    context.register_package_codec(LocalizedChoicePackage(check))
