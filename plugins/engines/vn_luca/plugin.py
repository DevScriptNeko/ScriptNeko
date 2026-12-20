"""Register explicit PAK, CZ and fixed-position Steam SCRIPT variants."""
from scriptneko.sdk import RasterImageCodec

from .little_busters_graphics import LittleBustersGraphics
from .little_busters_font import LittleBustersFontArchive, LittleBustersFontImage
from .little_busters_native import LittleBustersEnglish
from .little_busters_story import LittleBustersStory
from .archive import LucaPakCodec
from .descriptor_view import DescriptorViewCodec
from .summer_gallery import SummerPocketImageArchive
from .summer_layer_art import SummerLayerArchive
from .summer_safe_stills import SummerMixedArtArchive
from .summer_font import SummerFontArchive
from .summer_story import SummerDialogue, SummerStory
from .summer_display import SummerDisplayDialogue, SummerDisplayStory
from .summer_variable import SummerVariableDialogue, SummerVariableStory
from .cz import CzImageCodec
from .manual_background_alpha import LoopersManualBackgroundAlpha
from .script import LucaScript
from .loopers_dialogue import LoopersDialogue
from .loopers_pak import LoopersPak
from .loopers_font_archive import LoopersFontArchive
from .loopers_story import LoopersStory
from .loopers_locale import LOCALES as LOOPERS_LOCALES, LoopersLocaleStory, LoopersPublishedLocaleStory
from .loopers_titles_story import LoopersEnglishTitlesStory, LoopersPublishedTitlesStory
from .loopers_titles_dialogue import LoopersEnglishTitlesDialogue
from .voice_dialogue import LucaVoiceDialogue
from .voice_story import LucaVoiceStory
from .kanon_cg import KanonCgArchive, AirCgArchive
from .kanon_font_archive import KanonFontArchive
from .kanon_font import KanonFontImage
from .kanon_story import LOCALES, KanonStory
from .kanon_speakers import KanonSpeakerStory
from .ruby_pairs_editor_private import KanonRubyEditorStory

from .lunaria_font_archive import LunariaFontArchive
from .lunaria_boot_archive import LunariaBootArchive, LunariaBootRgba
from .lunaria_story import LunariaStory
from .lunaria_en_speakers import LunariaEnglishAuthoredStory
from .lunaria_locales import LOCALES as LUNARIA_LOCALES, LunariaLocaleStory


def setup(context):
    context.register_archive_codec(LucaPakCodec())
    context.register_archive_codec(DescriptorViewCodec())
    context.register_image_codec(CzImageCodec())
    context.register_image_codec(LoopersManualBackgroundAlpha())
    context.register_format(LucaScript())
    context.register_archive_codec(LoopersPak())
    context.register_archive_codec(LoopersFontArchive())
    context.register_archive_codec(KanonCgArchive())
    context.register_archive_codec(AirCgArchive())
    context.register_archive_codec(KanonFontArchive())
    context.register_image_codec(KanonFontImage())
    context.register_format(LoopersDialogue())
    context.register_package_codec(LoopersStory())
    context.register_format(LoopersEnglishTitlesDialogue())
    context.register_package_codec(LoopersEnglishTitlesStory())
    context.register_package_codec(LoopersPublishedTitlesStory())
    context.register_format(LucaVoiceDialogue())
    context.register_package_codec(LucaVoiceStory())
    for suffix, locale, language in LOCALES:
        kanon = KanonStory(suffix, locale, language)
        context.register_format(kanon.dialogue)
        context.register_package_codec(kanon)
        with_speakers = KanonSpeakerStory(suffix, locale, language)
        context.register_format(with_speakers.dialogue)
        context.register_package_codec(with_speakers)
    ruby = KanonRubyEditorStory()
    context.register_format(ruby.dialogue)
    context.register_package_codec(ruby)
    context.register_archive_codec(LunariaFontArchive())
    context.register_archive_codec(LunariaBootArchive())
    context.register_image_codec(LunariaBootRgba())
    lunaria = LunariaStory()
    context.register_format(lunaria.document_codec())
    context.register_package_codec(lunaria)
    for locale in LUNARIA_LOCALES:
        lunaria_locale = LunariaLocaleStory(locale)
        context.register_format(lunaria_locale.document_codec())
        context.register_package_codec(lunaria_locale)
    for locale in LOOPERS_LOCALES:
        loopers = LoopersLocaleStory(locale)
        context.register_format(loopers.dialogue)
        context.register_package_codec(loopers)
        context.register_package_codec(LoopersPublishedLocaleStory(locale))

    lunaria_en = LunariaEnglishAuthoredStory()
    context.register_format(lunaria_en.document_codec())
    context.register_package_codec(lunaria_en)

    context.register_archive_codec(LittleBustersGraphics())
    context.register_format(LittleBustersEnglish())
    context.register_package_codec(LittleBustersStory())
    context.register_image_codec(RasterImageCodec('vn_luca:png', version="1.0.0"))

    context.register_archive_codec(LittleBustersFontArchive())
    context.register_image_codec(LittleBustersFontImage())

    context.register_archive_codec(SummerPocketImageArchive())

    context.register_format(SummerDialogue())
    context.register_package_codec(SummerStory())

    context.register_format(SummerDisplayDialogue())
    context.register_package_codec(SummerDisplayStory())

    context.register_archive_codec(SummerFontArchive())

    context.register_format(SummerVariableDialogue())
    context.register_package_codec(SummerVariableStory())

    context.register_archive_codec(SummerLayerArchive())

    context.register_archive_codec(SummerMixedArtArchive())
