"""Register explicit RPA, raster and inert RPY/RPYC literal formats."""
from scriptneko.sdk import SingleFileArchiveCodec

from .archive import RPA3ArchiveCodec, RPA3Python2ArchiveCodec
from .starnova_native_names import StarnovaNames, StarnovaPackage
from .starnova_engine_messages import StarnovaEngineMessages, StarnovaEnginePair
from .compiled import CompiledRpycLiterals
from .analogue_message_pages import AnalogueMessagePages
from .korean_archive import AnalogueKoreanArchive, AnalogueKoreanExtendedArchive
from .korean_rpt import AnalogueKoreanRpt, AnalogueKoreanExtendedRpt
from .analogue_legacy_ui import AnalogueLegacyAdditiveUiText, AnalogueLegacyUiText
from .analogue_terminal import AnalogueTerminalOutput
from .analogue_engine_confirmations import AnalogueConfirmations, AnalogueEnginePair
from .analogue_owned_display import AnalogueOwnedDisplay
from .compiled_ui import CompiledDisplayText
from .caffeine_static_screens import CaffeineStaticScreens
from .caffeine_continuations import CaffeineContinuations
from .caffeine_route_continuations import CaffeineRouteContinuations
from .caffeine_camera_continuations import CaffeineCameraContinuations
from .caffeine_localized_extensions import CaffeineLocalizedExtensions, CaffeineFallbackActors
from .highway_ui import HighwayAuthoredUI
from .highway_preferences import HighwayPreferences
from .highway_marina import HighwayMarinaGallery
from .highway_credits_roles import HighwayCreditsRoles
from .highway_controller_help import HighwayControllerHelp
from .highway_timer_captions import HighwayTimerCaptions
from .highway_gallery_music_tooltips import HighwayGalleryMusicTooltips
from .highway_help_self_voicing import HighwayHelpAndSelfVoicing
from .highway_native_cast_display import HighwayNativeCastDisplay
from .highway_route import HighwayScriptRoutes
from .highway_alert_pair import HighwayAlertPairRoutes, HighwayPairedAlertText
from .sekimeiya_names import SekimeiyaNamedStory, SekimeiyaNamedTips, SekimeiyaSpeakerArchive
from .sekimeiya_notes_fields import SekimeiyaNoteFields
from .sekimeiya_question_fields import SekimeiyaQuestionFields
from .sekimeiya_caption_projection import SekimeiyaChoiceArchive, SekimeiyaChoiceCaptions
from .sekimeiya_display_routes import SekimeiyaDisplayArchive, SekimeiyaMusicLabels
from .sekimeiya_residual_tips_ui import SekimeiyaResidualUi
from .compiled_editable import EditableCompiledRpycLiterals
from .character_names import CharacterNamedRpyc
from .class09 import Class09
from .distant_english_ui import register_default_ui
from .our_life_default_lookup import register as register_our_life_lookups
from .distant_localized_saves import DistantLocalizedSaveScreens
from .cinderella_continuation import CinderellaContinuations
from .arcade_story_ui import ArcadeNamedStoryUI
from .arcade_continuation import ArcadeContinuationSpeakers
from .amrilato_narration import AmrilatoNarratorContinuations
from .amrilato_english_dictionary_archive import AmrilatoEnglishDictionaryArchive
from .amrilato_english_dictionary_projection import AmrilatoEnglishDictionary
from .arcade_flow import ArcadeContinuationFlow
from .arcade_branch import ArcadeBranchContinuations
from .arcade_effects import ArcadeEffectContinuations
from .arcade_credits import ArcadeCreditHeadings
from .arcade_named_image import ArcadeNamedImageText
from .kindred_native_speakers import KindredNativeArchive, KindredNativeSpeakers
from .kindred_display_fields import KindredDisplayFields
from .kindred_residual_display import KindredResidualDisplay
from .raster import RenpyRasterCodec
from .jpeg_png import RenpyJpegPng
from .loader_package import QualifiedImageLoaderPackage
from .ico_dib32 import IcoDib32Codec
from .ico_png import IcoPngCodec
from .large_rpyc_adapter import LargeCandidate
from .aseprite_layers import AsepriteLayersCodec
from .scenario import RpySourceLiterals
from .paired_source import PairedRpycSourceCodec
from .zodiac_names import ZodiacNamedRpyc, ZodiacScriptSet
from .poemwords import PoemWords
from .plain_notes import PlainNotes
from .sona_krkr_dialogue import SonaKrkrDialogue
from .purple_display_values import PurpleDisplay
from .choice_projection import SonaVisibleChoices, SonaVisibleChoiceArchive
from .sona_encyclopedia_body import SonaEncyclopediaBody

from .fatal_twelve_actor_format import FatalTwelveAuthoredSpeakers
from .fatal_twelve_actor_package import FatalTwelveActorPackage, FatalTwelveJapaneseActorPackage

from .fault_one_actor_format import FaultCharacterLabels
from .fault_one_actor_package import FaultOneActorPackage
from .fault_one_actor_ui import CombinedFaultUI
from .fault_two_actor_format import FaultTwoLabels
from .fault_two_actor_package import FaultTwoActorPackage
from .fault_two_actor_ui import FaultTwoUI
from .sound_drop_actor import SoundDropActors, SoundDropArchive
from .english_window_title import SoundDropEnglishWindowTitle
from .sound_drop_window_archive import SoundDropWindowArchive
from .shinrai_actor import ShinraiActors, ShinraiArchive
from .everlasting_locale_actor import EverlastingActor, EverlastingActorFiles
from .everlasting_ui import EverlastingUiTable
from .everlasting_window_title import EverlastingWindowTitle
from .everlasting_map_narration import EverlastingMapNarration

from .milk_body import MilkBodyAnswers

from .chinese_actor_package import FatalTwelveSimplifiedActorPackage, FatalTwelveTraditionalActorPackage

from .amrilato_jp2_icns import AmrilatoJP2Icon


def setup(context):
    context.register_archive_codec(RPA3ArchiveCodec())
    context.register_archive_codec(RPA3Python2ArchiveCodec())
    context.register_archive_codec(SingleFileArchiveCodec('vn_renpy_container:loose'))
    context.register_image_codec(RenpyRasterCodec())
    from .analogue_native_jpeg import AnalogueNativeJpeg
    context.register_image_codec(AnalogueNativeJpeg())
    from .katawa_native_jpeg import KatawaNativeJpeg
    context.register_image_codec(KatawaNativeJpeg())
    from .everlasting_jpeg_slot import EverlastingJpegSlotCodec
    context.register_image_codec(EverlastingJpegSlotCodec())
    from .fatal_twelve_jpeg_slot import FatalJpeg
    context.register_image_codec(FatalJpeg())
    from .sekimeiya_still_jpeg import SekimeiyaJpeg
    context.register_image_codec(SekimeiyaJpeg())
    from .fatal_twelve_shared_titles import FatalTwelveTitles
    context.register_format(FatalTwelveTitles())
    from .fault_one_jpeg_slot import FaultOneJpegSlot
    context.register_image_codec(FaultOneJpegSlot())
    from .fault_one_jpeg_slot import FaultTwoJpegSlot
    context.register_image_codec(FaultTwoJpegSlot())
    from .fault_two_clerk import FaultTwoClerkArchive, FaultTwoClerkText, FaultTwoScopedUi
    context.register_archive_codec(FaultTwoClerkArchive())
    context.register_format(FaultTwoClerkText())
    context.register_format(FaultTwoScopedUi())
    from .fault_two_window_caption import FaultTwoCaptionPackage, FaultTwoWindowCaption
    context.register_package_codec(FaultTwoCaptionPackage())
    context.register_format(FaultTwoWindowCaption())
    context.register_image_codec(RenpyJpegPng())
    from .highway_jpeg_lossless_116 import HighwayJpegLossless
    context.register_image_codec(HighwayJpegLossless())
    context.register_image_codec(IcoDib32Codec())
    context.register_image_codec(IcoPngCodec())
    context.register_image_codec(AsepriteLayersCodec())
    context.register_format(RpySourceLiterals())
    context.register_package_codec(StarnovaPackage())
    context.register_format(StarnovaEngineMessages())
    context.register_package_codec(StarnovaEnginePair())
    context.register_format(StarnovaNames())
    context.register_format(CompiledRpycLiterals())
    context.register_format(AnalogueMessagePages())
    context.register_format(AnalogueKoreanRpt())
    context.register_format(AnalogueKoreanExtendedRpt())
    context.register_archive_codec(AnalogueKoreanArchive())
    context.register_archive_codec(AnalogueKoreanExtendedArchive())
    context.register_format(AnalogueLegacyUiText())
    context.register_format(AnalogueLegacyAdditiveUiText())
    context.register_format(AnalogueTerminalOutput())
    context.register_format(CompiledDisplayText())
    context.register_format(CaffeineStaticScreens())
    context.register_format(CaffeineContinuations())
    context.register_format(CaffeineRouteContinuations())
    context.register_format(CaffeineCameraContinuations())
    context.register_format(CaffeineLocalizedExtensions())
    context.register_format(CaffeineFallbackActors())
    context.register_format(MilkBodyAnswers())
    context.register_format(HighwayAuthoredUI())
    context.register_format(HighwayPreferences())
    context.register_format(HighwayMarinaGallery())
    context.register_format(HighwayCreditsRoles())
    context.register_format(HighwayControllerHelp())
    context.register_format(HighwayTimerCaptions())
    from .highway_direct_quoted_speakers import HighwayDirectQuotedSpeakers
    context.register_format(HighwayDirectQuotedSpeakers())
    context.register_format(HighwayGalleryMusicTooltips())
    context.register_format(HighwayHelpAndSelfVoicing())
    context.register_format(HighwayPairedAlertText())
    context.register_format(HighwayNativeCastDisplay())
    context.register_package_codec(HighwayScriptRoutes())
    context.register_package_codec(HighwayAlertPairRoutes())
    context.register_format(SekimeiyaNamedTips())
    context.register_format(SekimeiyaNamedStory())
    context.register_format(SekimeiyaNoteFields())
    context.register_format(SekimeiyaQuestionFields())
    context.register_format(SekimeiyaChoiceCaptions())
    context.register_archive_codec(SekimeiyaChoiceArchive())
    context.register_archive_codec(SekimeiyaDisplayArchive())
    context.register_format(SekimeiyaMusicLabels())
    context.register_format(SekimeiyaResidualUi())
    context.register_archive_codec(SekimeiyaSpeakerArchive())
    context.register_format(EditableCompiledRpycLiterals())
    context.register_format(CharacterNamedRpyc())
    context.register_format(Class09())
    register_default_ui(context)
    register_our_life_lookups(context)
    context.register_format(DistantLocalizedSaveScreens())
    context.register_format(CinderellaContinuations())
    context.register_format(ArcadeNamedStoryUI())
    context.register_format(ArcadeContinuationSpeakers())
    context.register_format(AmrilatoNarratorContinuations())
    context.register_format(AmrilatoEnglishDictionary())
    context.register_archive_codec(AmrilatoEnglishDictionaryArchive())
    from .amrilato_practice_archive import PracticeDisplayArchive, PracticeDisplayFormat
    context.register_format(PracticeDisplayFormat())
    context.register_archive_codec(PracticeDisplayArchive())
    from .amrilato_custom_speech import EnglishCustomSpeech
    from .amrilato_answers import SpeechArchive, Fragments
    context.register_format(EnglishCustomSpeech())
    context.register_format(Fragments())
    context.register_archive_codec(SpeechArchive())
    context.register_format(ArcadeContinuationFlow())
    context.register_format(ArcadeBranchContinuations())
    context.register_format(ArcadeEffectContinuations())
    context.register_format(ArcadeCreditHeadings())
    context.register_format(ArcadeNamedImageText())
    context.register_archive_codec(KindredNativeArchive())
    context.register_format(KindredNativeSpeakers())
    context.register_format(KindredDisplayFields())
    context.register_format(KindredResidualDisplay())
    context.register_format(LargeCandidate())
    context.register_format(PoemWords())
    context.register_format(PlainNotes())
    context.register_format(SonaKrkrDialogue())
    from .sona_exact_display_speakers import SonaExactDisplaySpeakers
    context.register_format(SonaExactDisplaySpeakers())
    context.register_format(PurpleDisplay())
    context.register_format(SonaVisibleChoices())
    context.register_archive_codec(SonaVisibleChoiceArchive())
    context.register_format(SonaEncyclopediaBody())
    context.register_package_codec(PairedRpycSourceCodec())
    context.register_format(AnalogueConfirmations())
    context.register_format(AnalogueOwnedDisplay())
    context.register_package_codec(AnalogueEnginePair())
    context.register_format(ZodiacNamedRpyc())
    context.register_package_codec(ZodiacScriptSet())
    context.register_package_codec(QualifiedImageLoaderPackage())
    context.register_format(FatalTwelveAuthoredSpeakers())
    context.register_package_codec(FatalTwelveActorPackage())
    context.register_package_codec(FatalTwelveSimplifiedActorPackage())
    context.register_package_codec(FatalTwelveTraditionalActorPackage())
    context.register_package_codec(FatalTwelveJapaneseActorPackage())
    context.register_format(FaultCharacterLabels())
    context.register_package_codec(FaultOneActorPackage())
    context.register_format(CombinedFaultUI())
    context.register_format(FaultTwoLabels())
    from .fault_two_credit_body import FaultTwoCreditBody
    context.register_format(FaultTwoCreditBody())
    context.register_package_codec(FaultTwoActorPackage())
    context.register_format(FaultTwoUI())
    context.register_format(SoundDropActors())
    context.register_archive_codec(SoundDropArchive())
    context.register_archive_codec(SoundDropWindowArchive())
    context.register_format(SoundDropEnglishWindowTitle())
    context.register_format(ShinraiActors())
    context.register_archive_codec(ShinraiArchive())
    context.register_format(EverlastingActor())
    context.register_format(EverlastingUiTable())
    context.register_format(EverlastingWindowTitle())
    context.register_format(EverlastingMapNarration())
    context.register_package_codec(EverlastingActorFiles())
    context.register_image_codec(AmrilatoJP2Icon())
