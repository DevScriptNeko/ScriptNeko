from .pair import EnglishSlot
from .projection import EnglishProjection
from .complete_package import CompleteEnglishSlot
from .complete_text import CompleteEnglishProjection
from .speaker_names import EnglishNamedSpeakers
from .silver_maize_names import EnglishSilverMaizeSpeakers
from .localized_po import LocalizedPo, LocalizedPoSlots

def setup(context):
    context.register_package_codec(EnglishSlot())
    context.register_format(EnglishProjection())
    context.register_package_codec(CompleteEnglishSlot())
    context.register_format(CompleteEnglishProjection())
    context.register_format(EnglishNamedSpeakers())
    context.register_format(EnglishSilverMaizeSpeakers())
    context.register_package_codec(LocalizedPoSlots())
    context.register_format(LocalizedPo())
