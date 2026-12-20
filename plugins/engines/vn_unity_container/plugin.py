from .future_radio_loose import FutureRadioTextures, FutureRadioRaw, FutureRadioBc1, FutureRadioBc3
from .wee3_hd_bundle_textures import FullWee3UnityFS
from .wee3_hd_movie_baseline import Wee3MovieBaseline
from .bustafellows_movie_baseline import BustafellowsMovieBaseline
from .bustafellows_expanded_media import BackgroundMovie, ExpandedMovie
from .wee3_hd_screen_banner import Wee3ScreenBanner
from .wee3_hd_large_bc3_tiles import LargeWEE3BC3
from .wee_hd_rgba_graphics import WeeRgbaImage
from .wee3_fixed_palette_package import Wee3FixedPaletteArchive
from .wee3_fixed_palette_graphics import Wee3Bc1, Wee3Bc3
from .wee_hd_rgba_package import WeeHdRgbaAssets
from .wee_hd_graphics import WeeTextureStreams, WeeHdContextualPalette, WeeNativeBc1, WeeNativeBc3, WeeNativeBc7
from .wee_hd_locale_package import WeeHdContextualTextures
from .coffee2_stream_package import Coffee2StreamPackage, Unity2018StreamPackage, Unity2019StreamPackage, WeeNativePackage, OpusNativePackage, TinaTexturePackage
"""Lazy public SDK registration; no game profile or automatic lookup."""
from scriptneko.sdk import SingleFileArchiveCodec, Cancellation

from .archive import UnityFSArchiveCodec
from .raster import LooseRasterCodec
from .extended_bundle import PlainUnityFSArchiveCodec, LargeSpriteBundle
from .serialized import SerializedArchiveCodec
from .iffound_hdr_sidecar import IfFoundSkyboxSidecar
from .texture import RawTextureCodec
from .texture_package import SerializedTexturePackageCodec
from .inline_textures import InlineSerializedTextureCodec
from .bundle_textures import UnityTextureBundleCodec
from .csv_literals import CSVColumnLiterals
from .texture_bc3 import Bc3TextureCodec
from .bc3_package import Bc3SerializedPackageCodec
from .bc3_bundle import Bc3UnityTextureBundleCodec
from .exact_textures import ExactRawTextureCodec, ExactBc1TextureCodec, ExactBc3TextureCodec
from .higurashi_bc1_neutral import HigurashiNeutralBC1
from .mixed_package import MixedSerializedTexturePackageCodec
from .streamed_2021 import Streamed2021BundleCodec, Streamed2021ImageCodec
from .v15_batch import V15BatchArchiveCodec
from .marked_textasset import MarkedTextAsset
from .letter_xml_dialogue import LetterXmlDialogue
from .letter_native_text import LetterNativeText
from .opus_story import OpusStoryEnglish
from .opus_scene_package import OpusScenePackage
from .tina_book import TinaAdvBook
from .buried_speech import BuriedSpeech
from .buried_speech_package import BuriedSpeechPackage
from .buried_texture_archive import BuriedTextureArchive
from .corpse_factory import CorpseFactoryPrint
from .love_money_package import LoveMoneyPackage
from .love_money_text import LoveMoneyEnglish
from .love_money_textures import LoveMoneyTextureArchive, StrippedMovieBundle
from .love_money_ui_text import LoveMoneyUI
from .love_money_ui_archive import LoveMoneyUIArchive
from .love_money_named import LoveMoneyNamedPackage, LoveMoneyNamedText
from .love_money_loose import LoveMoneyLoosePackage, LoveMoneyLooseRaw
from .love_money_es_story import LoveMoneySpanishPackage, LoveMoneySpanishText
from .love_money_es_ui import LoveMoneySpanishUI, LoveMoneySpanishUIArchive
from .love_money_locales import (LoveMoneyLocalizedPackage, LoveMoneyLocalizedText, LoveMoneyThreeLocalePackage, LoveMoneyThreeLocaleText)
from .love_money_ru_named import LoveMoneyRussianNamedPackage, LoveMoneyRussianNamedText
from .love_money_locales import RecoveredLocalePackage, RecoveredLocaleText
from .love_money_locales import LoveMoneyFourLocalePackage, LoveMoneyFourLocaleText
from .love_money_ru_ui import LoveMoneyRussianUI, LoveMoneyRussianUIArchive
from .bustafellows_textures import BustafellowsBc7, BustafellowsRootTextures, BustafellowsTextureArchive
from .bustafellows_root_sprite_textures import BustafellowsRootBc1, BustafellowsRootBc3, BustafellowsRootBc7, BustafellowsRootSpriteTextures
from .somnium2_assets import Somnium2TexturePackage
from .nosleep_textures import NoSleepBc1, NoSleepBc3, NoSleepBc7, NoSleepTextureArchive
from .oxenfree_dialogue import OxenfreeDialogue
from .oxenfree_finale_fallback import OxenfreeFinaleFallback
from .oxenfree_finale_package import OxenfreeFinalePackage
from .oxenfree_choice_family import ChoiceDocument, OxenfreeChoiceFamily
from .oxenfree_scene_choices import OxenfreeSceneChoiceLiterals
from .oxenfree_contextual import OxenfreeContextPackage, OxenfreeContextText
from .oxenfree_additional_bundles import OxenfreeMediumContextPackage, OxenfreeNoteTextureArchive
from .oxenfree_loose import OxenfreeLoosePackage
from .oxenfree_splash_package import OxenfreeSplashPackage
from .oxenfree_localization import OxenfreeLocalizationReference
from .oxenfree_assets import OxenfreeBc1, OxenfreeBc3, OxenfreeBc7, OxenfreeDialogueArchive, OxenfreeTextureArchive
from .death_mark_ii import DeathMarkText
from .death_mark_effect_text import DeathMarkEffects
from .death_mark_branch_and_stem_speakers import DeathMarkBranchAndStemSpeakers
from .death_mark_resume_and_title_speakers import DeathMarkResumeAndTitleSpeakers, DeathMarkHazukiSelfIdentification, DeathMarkLastThreeStockRoles
from .death_mark_explicit_speaker import DeathMarkExplicitSpeakers, DeathMarkPlayerTitleSpeakers, DeathMarkConsistentTitleSpeakers, DeathMarkSequentialTitleSpeakers, DeathMarkDisplayTitleSpeakers
from .death_mark_effect_owner import EffectOwner as DeathMarkEffectOwner
from .death_mark_large_bc7 import LargeAtlasArchive, LargeAtlasBC7
from .death_mark_loose_qualified import DeathMarkLooseWriter, DeathMarkLooseRaw
from .death_mark_linked_atlas import DeathMarkLinkedTextures
from .death_mark_locale_projection import LocaleOwner as DeathMarkLocaleOwner
from .death_mark_ii_assets import DeathMarkBc1, DeathMarkBc3, DeathMarkBc7, DeathMarkSpeechPackage, DeathMarkTextureArchive
from .corpse_factory_package import CorpseFactoryPackage
from .corpse_factory_texture import CorpseFactoryBc1, CorpseFactoryBc3, CorpseFactoryBc7
from .naninovel_script import NaninovelPrint
from .naninovel_texture import NaninovelBc1Texture, NaninovelBc3Texture
from .letter_xml_archive import LetterXmlArchive, SeaBedScenarioArchive, TinaBookArchive, NaninovelScriptArchive
from .seabed_texture_archive import NaninovelTextureArchive, SeaBedTextureArchive
from .yarn_textasset import YarnTextAsset
from .locale_bundle_package import LocaleBundledPackage
from .yarn_bundle import YarnBundleFormat


from .iffound_loca_format import IfFoundLoca
from .iffound_controlled import IfFoundControlledEnglish, IfFoundControlledLocales
from .iffound_native_actors import IfFoundNativeActors, IfFoundNativeActorLocales, IfFoundBc1, IfFoundBc3, IfFoundBc7, IfFoundRaw
from .iffound_fallback_say import IfFoundFallbackSay
from .iffound_fallback_ui import IfFoundFallbackUi
from .iffound_residual_package import IfFoundLocalizedResidualPackage
from .iffound_rgb_cube import IfFoundRgbCubemap, IfFoundRgbCubemapPackage
from .iffound_polish_package import IfFoundPolishLabelPackage
from .iffound_package import IfFoundPackage
from .unbound_i2_format import UnboundI2
from .unbound_i2_package import UnboundI2Package

from .iffound_stream_package import IfFoundStreamPackage

from .unbound_multi_stream_package import UnboundStreamedRGB

from .unbound_plus_i2_package import UnboundI2Plus
from .unbound_literal_package import UnboundLiteralPackage
from .unbound_initial_ui import UnboundInitialUi
from .unbound_ui_package import UnboundUiLiteralPackage, UnboundUiGraphicsPackage, UnboundUiStandalonePackage, UnboundUiStandaloneArchive
from .unbound_i2_literals import UnboundI2Literals
from .unbound_complete_graphics import UnboundCompleteGraphics
from .unbound_plus_package import MultiPlus
from .alpha_mask import AlphaMask
from .inline_empty_stream import InlineEmptyStream
from .grasshopper_message import GrasshopperMessageTable, WardInlineChatSpeakerTable
from .grasshopper_message import WardCompoundChat, WardEnclosedSenderLines
from .silver_case_chapter import SilverCaseChapterText
from .silver_case_ui_package import (SilverCaseResourcesUiPackage, SilverCaseSceneUiPackage,
                                     SilverCaseUiArchive, SilverCaseResourcesCrunchPackage)
from .silver_case_ui_text import SilverCaseUiText
from .silver_case_managed_ui import SilverCaseManagedFormat, SilverCaseManagedPackage
from .silver_case_contact import SilverCaseContactLabels
from .silver_case_quiz import GrasshopperQuizTable
from .silver_case_resources import SilverCaseResourcePackage
from .ward_fimg_atlas import WardFimgAtlas
from .ward_logo_dots import WardResourcesWithTitleLogo, WardTitleLogoDots
from .ward_title_vectors import WardResourcesWithTitleVectors, WardTitleVectorPositions
from .ward_face_name_labels import WardResourcesWithFaceLabels, WardFaceNameLabels
from .ward_placebo_dots import WardPlaceboMaskArchive, WardPlaceboMaskImage
from .ward_managed_display import WardManagedDisplayArchive, WardManagedDisplayFormat
from .ward_video_sidecar import WardVideoSidecar
from .ward_resource_package import WardResourcePackage
from .grasshopper_native import (
    GrasshopperPackage, GrasshopperScenePackage, GrasshopperWardScenePackage, GrasshopperWardShadowScenePackage,
)
from .grasshopper_texture import GrasshopperRaw, GrasshopperBc1, GrasshopperBc3, GrasshopperBc7, GrasshopperWardShadowMask

from .circus_native import CircusInlineImage, CircusNativeArchive, CircusOutputArchive
from .circus_text import CircusMessageCodec, CircusOutputMessageCodec
from .circus_menu import CircusMenuArchive, CircusMenuCodec
from .circus_startup import CircusStartupTextCodec
from .circus_startup_font import CircusStartupFontPackage
from .bustafellows_large import BustafellowsLargeArchive
from .oxenfree_large import OxenfreeLargeSceneArchive
from .root_letter_assets import RootLetterAssets
from .root_letter_dialogue import RootLetterDialogue
from .root_letter_texture import RootLetterTexture
from .root_letter_staffroll import RootLetterStaffRoll
from .root_letter_movie_subtitles import RootLetterMovieSubtitle
from .root_letter_caption_assets import RootLetterCaptionAssets
from .root_letter_ui_assets import RootLetterGalleryCaption, RootLetterUIAssets
from .root_letter_ui_strl import RootLetterUIStrl
from .root_letter_script_db import RootLetterScriptDB, RootLetterScriptDBAssets
from .root_letter_column_display import RootLetterColumnDisplay, RootLetterColumnDisplayAssets
from .root_letter_gallery_scenario import RootLetterGalleryScenarios, RootLetterGalleryScenarioAssets
from .root_letter_area_chara import RootLetterAreaChara, RootLetterAreaCharaAssets
from .root_letter_gallery_titles import RootLetterGalleryTitles, RootLetterGalleryTitlesAssets
from .root_letter_serialized_ui import RootLetterImePlaceholder, RootLetterSerializedUIAssets
from .hatoful_assets import HatofulAssets, HatofulTexture
from .hatoful_dialogue import HatofulDialogue
from .hatoful_localisation_package import HatofulLocaleGraphics, HatofulLocaleProjection, HatofulTablePackage
from .norco_package import NorcoBc1, NorcoBc3, NorcoBc7, NorcoInline, NorcoPackage, NorcoStandalone
from .norco_yarn import NorcoYarn
from .norco_qualified_fields import NorcoQualifiedFields, NorcoQualifiedPackage
from .norco_locale_fields import NorcoLocaleFields, NorcoLocalePackage
from .norco_resource_bundle import NorcoResourceBundle, NorcoResourcePackage
from .norco_expanded_resources import NorcoExpandedResources, NorcoExpandedResourcesPackage
from .norco_expanded_resources import NorcoCallerResources, NorcoCallerResourcesPackage
from .norco_expanded_resources import NorcoSceneLiterals
from .norco_expanded_resources import NorcoSaveIcon
from .norco_colon_fields import NorcoColonFields, NorcoColonPackage
from .norco_room_fields import NorcoRoom80Fields, NorcoRoom80Package, NorcoRoom114Fields, NorcoRoom114Package


from .will_archive import WillArchive, WillBc1, WillBc3, WillBc7
from .will_po import WillPo
from .will_locale import WillNamedPo, WillNamedStory
from .will_caption_original import WillCaptionOriginal
from .will_story_package import WillStoryPackage


from .will_crunch_archive import WillCrunchArchive


from .hou_scene_labels import HouPlusLabel, HouPlusLabelTexturePackage


from .hou_chapter_jump_labels import HouPlusMenuText, HouPlusExtendedMenuPackage

def setup(context):
    context.register_format(HouPlusMenuText())
    context.register_package_codec(HouPlusExtendedMenuPackage())
    context.register_format(HouPlusLabel())
    context.register_package_codec(HouPlusLabelTexturePackage())
    from .rose2_textures import Rose2BC3, Rose2BC7
    from .rose2_all_textures import Rose2AllPackage, Rose2BC1, Rose2InlineAlpha
    context.register_package_codec(Rose2AllPackage())
    context.register_image_codec(Rose2BC1())
    context.register_image_codec(Rose2BC3())
    context.register_image_codec(Rose2BC7())
    context.register_image_codec(Rose2InlineAlpha())
    from .raging_immediate_commands import RagingLoopImmediateCommandMessages
    from .raging_styled_combined import RagingLoopStyledMessagesAndChoices
    from .raging_extra_literals import AdditionalLiterals
    context.register_format(RagingLoopImmediateCommandMessages())
    context.register_format(RagingLoopStyledMessagesAndChoices())
    context.register_format(AdditionalLiterals())
    from .raging_loop import RagingLoopMessages
    from .raging_auxiliary import RagingLoopAuxiliary
    from .raging_combined import RagingLoopMessagesAndChoices
    from .raging_textures import RagingLoopTexturePackage, RagingLoopRaw, RagingLoopBc1, RagingLoopBc3
    context.register_format(RagingLoopMessages())
    context.register_format(RagingLoopAuxiliary())
    context.register_format(RagingLoopMessagesAndChoices())
    context.register_package_codec(RagingLoopTexturePackage())
    context.register_image_codec(RagingLoopRaw())
    context.register_image_codec(RagingLoopBc1())
    context.register_image_codec(RagingLoopBc3())
    context.register_archive_codec(UnityFSArchiveCodec())
    context.register_archive_codec(LetterXmlArchive())
    context.register_archive_codec(SeaBedScenarioArchive())
    context.register_archive_codec(TinaBookArchive())
    context.register_archive_codec(NaninovelScriptArchive())
    context.register_archive_codec(SeaBedTextureArchive())
    context.register_archive_codec(BuriedTextureArchive())
    context.register_archive_codec(NaninovelTextureArchive())
    context.register_archive_codec(SingleFileArchiveCodec('vn_unity_container:loose', version='1.0.0'))
    context.register_image_codec(LooseRasterCodec())
    context.register_archive_codec(PlainUnityFSArchiveCodec())
    context.register_archive_codec(StrippedMovieBundle())
    context.register_archive_codec(LargeSpriteBundle())
    context.register_archive_codec(SerializedArchiveCodec())
    context.register_archive_codec(IfFoundSkyboxSidecar())
    context.register_archive_codec(InlineSerializedTextureCodec())
    context.register_archive_codec(UnityTextureBundleCodec())
    context.register_package_codec(SerializedTexturePackageCodec())
    context.register_package_codec(Coffee2StreamPackage())
    context.register_package_codec(FutureRadioTextures())
    context.register_package_codec(Unity2019StreamPackage())
    context.register_package_codec(Unity2018StreamPackage())
    context.register_package_codec(WeeNativePackage())
    context.register_package_codec(Wee3FixedPaletteArchive())
    context.register_archive_codec(FullWee3UnityFS())
    context.register_archive_codec(Wee3MovieBaseline())
    context.register_archive_codec(BustafellowsMovieBaseline())
    context.register_archive_codec(ExpandedMovie())
    context.register_archive_codec(BackgroundMovie())
    context.register_image_codec(Wee3ScreenBanner())
    context.register_image_codec(LargeWEE3BC3())
    context.register_image_codec(Wee3Bc1())
    context.register_image_codec(Wee3Bc3())
    context.register_package_codec(WeeHdContextualTextures())
    context.register_package_codec(WeeTextureStreams())
    context.register_package_codec(WeeHdContextualPalette())
    context.register_package_codec(WeeHdRgbaAssets())
    context.register_image_codec(WeeRgbaImage())
    context.register_image_codec(WeeNativeBc1())
    context.register_image_codec(WeeNativeBc3())
    context.register_image_codec(WeeNativeBc7())
    context.register_package_codec(OpusNativePackage())
    context.register_package_codec(OpusScenePackage())
    context.register_package_codec(TinaTexturePackage())
    context.register_image_codec(RawTextureCodec())
    context.register_format(CSVColumnLiterals())
    context.register_image_codec(Bc3TextureCodec())
    context.register_package_codec(Bc3SerializedPackageCodec())
    context.register_archive_codec(Bc3UnityTextureBundleCodec())
    context.register_image_codec(ExactRawTextureCodec())
    context.register_image_codec(ExactBc1TextureCodec())
    context.register_image_codec(HigurashiNeutralBC1())
    context.register_image_codec(ExactBc3TextureCodec())
    context.register_package_codec(MixedSerializedTexturePackageCodec())
    context.register_archive_codec(Streamed2021BundleCodec())
    context.register_image_codec(Streamed2021ImageCodec())
    context.register_archive_codec(V15BatchArchiveCodec())
    context.register_format(MarkedTextAsset())
    context.register_format(LetterXmlDialogue())
    context.register_format(LetterNativeText())
    context.register_format(OpusStoryEnglish())
    context.register_format(TinaAdvBook())
    context.register_format(BuriedSpeech())
    context.register_format(DeathMarkText())
    context.register_format(DeathMarkEffects())
    context.register_format(DeathMarkExplicitSpeakers())
    context.register_format(DeathMarkPlayerTitleSpeakers())
    context.register_format(DeathMarkConsistentTitleSpeakers())
    context.register_format(DeathMarkSequentialTitleSpeakers())
    context.register_format(DeathMarkDisplayTitleSpeakers())
    context.register_format(DeathMarkBranchAndStemSpeakers())
    context.register_format(DeathMarkResumeAndTitleSpeakers())
    context.register_format(DeathMarkHazukiSelfIdentification())
    context.register_format(DeathMarkLastThreeStockRoles())
    context.register_package_codec(DeathMarkSpeechPackage())
    context.register_archive_codec(DeathMarkTextureArchive())
    context.register_image_codec(DeathMarkBc1())
    context.register_image_codec(DeathMarkBc3())
    context.register_image_codec(DeathMarkBc7())
    context.register_archive_codec(LargeAtlasArchive())
    context.register_image_codec(LargeAtlasBC7())
    context.register_package_codec(DeathMarkLooseWriter())
    context.register_package_codec(DeathMarkLinkedTextures())
    context.register_package_codec(DeathMarkLocaleOwner())
    context.register_package_codec(DeathMarkEffectOwner())
    context.register_image_codec(DeathMarkLooseRaw())
    context.register_package_codec(BuriedSpeechPackage())
    context.register_format(CorpseFactoryPrint())
    context.register_format(LoveMoneyEnglish())
    context.register_package_codec(LoveMoneyPackage())
    context.register_archive_codec(LoveMoneyTextureArchive())
    context.register_format(LoveMoneyUI())
    context.register_archive_codec(LoveMoneyUIArchive())
    context.register_format(LoveMoneyNamedText())
    context.register_package_codec(LoveMoneyNamedPackage())
    context.register_package_codec(LoveMoneyLoosePackage())
    context.register_image_codec(LoveMoneyLooseRaw())
    context.register_format(LoveMoneySpanishText())
    context.register_format(LoveMoneySpanishUI())
    context.register_archive_codec(LoveMoneySpanishUIArchive())
    context.register_package_codec(LoveMoneySpanishPackage())
    context.register_format(LoveMoneyLocalizedText())
    context.register_package_codec(LoveMoneyLocalizedPackage())
    context.register_package_codec(LoveMoneyThreeLocalePackage())
    context.register_format(LoveMoneyThreeLocaleText())
    context.register_format(LoveMoneyFourLocaleText())
    context.register_package_codec(LoveMoneyFourLocalePackage())
    context.register_format(RecoveredLocaleText())
    context.register_package_codec(RecoveredLocalePackage())
    from .lmrr_zh_exact import ExactLocaleText
    context.register_format(ExactLocaleText())
    from .lmrr_zh_catalog import LocalCatalogPackage
    context.register_package_codec(LocalCatalogPackage())
    from .lmrr_en_exact import ExactEnglishText, EnglishCatalogPackage
    context.register_format(ExactEnglishText())
    context.register_package_codec(EnglishCatalogPackage())
    context.register_package_codec(LoveMoneyRussianNamedPackage())
    context.register_format(LoveMoneyRussianNamedText())
    context.register_format(LoveMoneyRussianUI())
    context.register_archive_codec(LoveMoneyRussianUIArchive())
    context.register_archive_codec(BustafellowsTextureArchive())
    context.register_archive_codec(BustafellowsRootTextures())
    context.register_archive_codec(BustafellowsRootSpriteTextures())
    from .bustafellows_root_sprite_textures import PhoneFormat, PhoneAtlas, BustafellowsAlpha, BustafellowsR8Image
    context.register_format(PhoneFormat())
    context.register_archive_codec(PhoneAtlas())
    context.register_image_codec(BustafellowsAlpha())
    context.register_image_codec(BustafellowsR8Image())
    context.register_image_codec(BustafellowsRootBc1())
    context.register_image_codec(BustafellowsRootBc3())
    context.register_image_codec(BustafellowsRootBc7())
    context.register_image_codec(BustafellowsBc7())
    context.register_package_codec(Somnium2TexturePackage())
    context.register_archive_codec(NoSleepTextureArchive())
    context.register_image_codec(NoSleepBc1())
    context.register_image_codec(NoSleepBc3())
    context.register_image_codec(NoSleepBc7())
    context.register_format(OxenfreeDialogue())
    context.register_format(OxenfreeFinaleFallback())
    context.register_package_codec(OxenfreeFinalePackage())
    context.register_format(ChoiceDocument())
    context.register_package_codec(OxenfreeChoiceFamily())
    context.register_format(OxenfreeSceneChoiceLiterals())
    context.register_format(OxenfreeLocalizationReference())
    context.register_format(OxenfreeContextText())
    context.register_package_codec(OxenfreeContextPackage())
    context.register_package_codec(OxenfreeMediumContextPackage())
    context.register_package_codec(OxenfreeLoosePackage())
    context.register_package_codec(OxenfreeSplashPackage())
    context.register_archive_codec(OxenfreeDialogueArchive())
    context.register_archive_codec(OxenfreeTextureArchive())
    context.register_archive_codec(OxenfreeNoteTextureArchive())
    context.register_image_codec(OxenfreeBc1())
    context.register_image_codec(OxenfreeBc3())
    context.register_image_codec(OxenfreeBc7())
    context.register_package_codec(CorpseFactoryPackage())
    context.register_image_codec(CorpseFactoryBc1())
    context.register_image_codec(CorpseFactoryBc3())
    context.register_image_codec(CorpseFactoryBc7())
    context.register_format(NaninovelPrint())
    context.register_image_codec(NaninovelBc1Texture())
    context.register_image_codec(FutureRadioRaw())
    context.register_image_codec(FutureRadioBc1())
    context.register_image_codec(FutureRadioBc3())
    context.register_image_codec(NaninovelBc3Texture())
    context.register_format(YarnTextAsset())
    context.register_package_codec(LocaleBundledPackage())
    context.register_format(YarnBundleFormat())

    context.register_format(IfFoundLoca())
    context.register_format(IfFoundControlledEnglish())
    context.register_format(IfFoundControlledLocales())
    context.register_package_codec(IfFoundNativeActors())
    context.register_package_codec(IfFoundNativeActorLocales())
    context.register_package_codec(IfFoundLocalizedResidualPackage())
    context.register_package_codec(IfFoundRgbCubemapPackage())
    context.register_package_codec(IfFoundPolishLabelPackage())
    context.register_image_codec(IfFoundRgbCubemap())
    context.register_format(IfFoundFallbackSay())
    context.register_format(IfFoundFallbackUi())
    context.register_image_codec(IfFoundBc1())
    context.register_image_codec(IfFoundBc3())
    context.register_image_codec(IfFoundBc7())
    context.register_image_codec(IfFoundRaw())
    context.register_package_codec(IfFoundPackage())
    context.register_format(UnboundI2())
    context.register_package_codec(UnboundI2Package())

    context.register_package_codec(IfFoundStreamPackage())
    context.register_package_codec(UnboundStreamedRGB())
    context.register_package_codec(UnboundI2Plus())
    context.register_package_codec(UnboundLiteralPackage())
    context.register_format(UnboundInitialUi())
    context.register_package_codec(UnboundUiLiteralPackage())
    context.register_package_codec(UnboundUiGraphicsPackage())
    context.register_package_codec(UnboundUiStandalonePackage())
    context.register_archive_codec(UnboundUiStandaloneArchive())
    context.register_package_codec(UnboundCompleteGraphics())
    context.register_format(UnboundI2Literals())
    context.register_package_codec(MultiPlus())
    context.register_image_codec(AlphaMask())
    context.register_image_codec(InlineEmptyStream())
    context.register_format(GrasshopperMessageTable())
    context.register_format(WardInlineChatSpeakerTable())
    context.register_format(WardCompoundChat())
    context.register_format(WardEnclosedSenderLines())
    from .ward_angled_chat import WardAngledChat, WardAngledResources
    context.register_package_codec(WardAngledResources())
    context.register_format(WardAngledChat())
    context.register_format(SilverCaseChapterText())
    context.register_format(GrasshopperQuizTable())
    context.register_format(SilverCaseContactLabels())
    context.register_package_codec(SilverCaseResourcePackage())
    context.register_format(SilverCaseUiText())
    from scriptneko.sdk import RasterImageCodec
    from .silver_polish_pair import SilverPolishPair, IMAGE_ID as silver_polish_image
    context.register_package_codec(SilverPolishPair())
    context.register_image_codec(RasterImageCodec(silver_polish_image, version='1.0.0'))
    context.register_format(SilverCaseManagedFormat())
    context.register_archive_codec(SilverCaseUiArchive())
    context.register_package_codec(SilverCaseResourcesUiPackage())
    context.register_package_codec(SilverCaseResourcesCrunchPackage())
    context.register_package_codec(SilverCaseSceneUiPackage())
    context.register_package_codec(SilverCaseManagedPackage())
    context.register_package_codec(GrasshopperPackage())
    context.register_package_codec(GrasshopperScenePackage())
    context.register_package_codec(GrasshopperWardScenePackage())
    context.register_package_codec(GrasshopperWardShadowScenePackage())
    context.register_package_codec(WardResourcePackage())
    context.register_package_codec(WardResourcesWithTitleLogo())
    context.register_package_codec(WardResourcesWithTitleVectors())
    context.register_package_codec(WardResourcesWithFaceLabels())
    context.register_image_codec(GrasshopperRaw())
    context.register_image_codec(GrasshopperBc1())
    context.register_image_codec(GrasshopperBc3())
    context.register_image_codec(GrasshopperBc7())
    context.register_image_codec(GrasshopperWardShadowMask())
    context.register_image_codec(WardFimgAtlas())
    context.register_image_codec(WardTitleLogoDots())
    context.register_image_codec(WardPlaceboMaskImage())
    context.register_format(WardManagedDisplayFormat())
    context.register_format(WardTitleVectorPositions())
    context.register_format(WardFaceNameLabels())
    context.register_format(CircusMessageCodec())
    context.register_format(CircusOutputMessageCodec())
    context.register_format(CircusMenuCodec())
    context.register_format(CircusStartupTextCodec())
    context.register_package_codec(CircusStartupFontPackage())
    context.register_archive_codec(CircusNativeArchive())
    context.register_archive_codec(CircusOutputArchive())
    context.register_archive_codec(CircusMenuArchive())
    context.register_image_codec(CircusInlineImage())
    context.register_archive_codec(BustafellowsLargeArchive())
    context.register_archive_codec(OxenfreeLargeSceneArchive())
    context.register_package_codec(RootLetterAssets())
    context.register_format(RootLetterDialogue())
    context.register_image_codec(RootLetterTexture())
    context.register_format(RootLetterStaffRoll())
    context.register_format(RootLetterMovieSubtitle())
    context.register_package_codec(RootLetterCaptionAssets())
    context.register_format(RootLetterUIStrl())
    context.register_format(RootLetterGalleryCaption())
    context.register_package_codec(RootLetterUIAssets())
    context.register_format(RootLetterScriptDB())
    context.register_package_codec(RootLetterScriptDBAssets())
    context.register_format(RootLetterColumnDisplay())
    context.register_package_codec(RootLetterColumnDisplayAssets())
    context.register_format(RootLetterGalleryScenarios())
    context.register_package_codec(RootLetterGalleryScenarioAssets())
    context.register_format(RootLetterAreaChara())
    context.register_package_codec(RootLetterAreaCharaAssets())
    context.register_format(RootLetterGalleryTitles())
    context.register_package_codec(RootLetterGalleryTitlesAssets())
    context.register_format(RootLetterImePlaceholder())
    context.register_package_codec(RootLetterSerializedUIAssets())
    context.register_package_codec(HatofulAssets())
    context.register_format(HatofulDialogue())
    context.register_format(HatofulLocaleProjection())
    context.register_package_codec(HatofulTablePackage())
    context.register_package_codec(HatofulLocaleGraphics())
    context.register_image_codec(HatofulTexture())
    context.register_format(NorcoYarn())
    context.register_archive_codec(NorcoStandalone())
    context.register_package_codec(NorcoPackage())
    context.register_format(NorcoQualifiedFields())
    context.register_package_codec(NorcoQualifiedPackage())
    context.register_format(NorcoLocaleFields())
    context.register_package_codec(NorcoLocalePackage())
    context.register_format(NorcoResourceBundle())
    context.register_package_codec(NorcoResourcePackage())
    context.register_format(NorcoExpandedResources())
    context.register_package_codec(NorcoExpandedResourcesPackage())
    context.register_format(NorcoCallerResources())
    context.register_package_codec(NorcoCallerResourcesPackage())
    context.register_format(NorcoSceneLiterals())
    context.register_image_codec(NorcoSaveIcon())
    context.register_format(NorcoColonFields())
    context.register_package_codec(NorcoColonPackage())
    context.register_format(NorcoRoom80Fields())
    context.register_package_codec(NorcoRoom80Package())
    context.register_format(NorcoRoom114Fields())
    context.register_package_codec(NorcoRoom114Package())
    context.register_image_codec(NorcoBc1())
    context.register_image_codec(NorcoBc3())
    context.register_image_codec(NorcoBc7())
    context.register_image_codec(NorcoInline())

    from .mermaid_archives import MermaidTextArchive, MermaidTextureArchive, MermaidBc1, MermaidBc3, MermaidBc7
    from .mermaid_package import MermaidClearDialoguePackage, MermaidDialoguePackage
    from .mermaid_text import MermaidHazyText
    from .mermaid_large import MermaidLargeArchive, MermaidLargeRaw
    context.register_archive_codec(MermaidTextArchive())
    context.register_archive_codec(MermaidTextureArchive())
    context.register_package_codec(MermaidDialoguePackage())
    context.register_package_codec(MermaidClearDialoguePackage())
    from .mermaid_rights_title import MermaidRightsDialoguePackage, MermaidRightsTitleText
    context.register_format(MermaidRightsTitleText())
    context.register_package_codec(MermaidRightsDialoguePackage())
    from .mermaid_compact_en import MermaidAuthoredIntroEnglishPackage, MermaidCompactEnglishPackage
    context.register_package_codec(MermaidCompactEnglishPackage())
    context.register_package_codec(MermaidAuthoredIntroEnglishPackage())
    from .mermaid_dominant_branch import MermaidDominantBranchEnglishPackage
    context.register_package_codec(MermaidDominantBranchEnglishPackage())
    from .mermaid_compact_stills import MermaidPackedBcArchive, MermaidPackedCompleteArchive, MermaidPackedSmallArchive, MermaidPackedR8Archive
    context.register_archive_codec(MermaidPackedBcArchive())
    context.register_archive_codec(MermaidPackedCompleteArchive())
    context.register_archive_codec(MermaidPackedSmallArchive())
    context.register_archive_codec(MermaidPackedR8Archive())
    from .mermaid_credit_headings import CreditHeadingsPackage, CreditHeadingsText
    context.register_format(CreditHeadingsText())
    context.register_package_codec(CreditHeadingsPackage())
    context.register_format(MermaidHazyText())
    context.register_image_codec(MermaidBc1())
    context.register_image_codec(MermaidBc3())
    context.register_image_codec(MermaidBc7())
    context.register_archive_codec(MermaidLargeArchive())
    context.register_image_codec(MermaidLargeRaw())
    from .somnium2_assets import Somnium2TextureBundle, Somnium2Bc1, Somnium2Bc3, Somnium2Bc7
    context.register_archive_codec(Somnium2TextureBundle())
    context.register_image_codec(Somnium2Bc1())
    context.register_image_codec(Somnium2Bc3())
    context.register_image_codec(Somnium2Bc7())
    from .crunch_image import NativeCrunchImage
    context.register_image_codec(NativeCrunchImage())
    from .mermaid_complete import MermaidCompleteArchive, MermaidCompleteBc3
    context.register_archive_codec(MermaidCompleteArchive())
    context.register_image_codec(MermaidCompleteBc3())
    from .somnium2_large import Somnium2LargeArchive, Somnium2LargeRaw, Somnium2LargeBc7
    context.register_archive_codec(Somnium2LargeArchive())
    context.register_image_codec(Somnium2LargeRaw())
    context.register_image_codec(Somnium2LargeBc7())
    from .mermaid_r8 import MermaidR8Archive, MermaidR8Image
    context.register_archive_codec(MermaidR8Archive())
    context.register_image_codec(MermaidR8Image())
    from .mermaid_small_complete import MermaidSmallCompleteArchive
    context.register_archive_codec(MermaidSmallCompleteArchive())
    from .mermaid_outer_package import MermaidOuterTexturePackage
    from .mermaid_menu_title import MenuTitlePackage, MenuTitleText
    context.register_package_codec(MermaidOuterTexturePackage())
    context.register_package_codec(MenuTitlePackage())
    context.register_format(MenuTitleText())
    from .will_crunch_archive import WillCrunchPhysical
    context.register_package_codec(WillCrunchPhysical())
    from .somnium2_complete import (Somnium2AllBundle, Somnium2AllLarge, Somnium2AllPhysical,
                                   Somnium2AllRaw, Somnium2AllBc1, Somnium2AllBc3, Somnium2AllBc7)
    from .somnium2_material_hdr import Somnium2MaterialArchive
    context.register_archive_codec(Somnium2AllBundle())
    context.register_archive_codec(Somnium2MaterialArchive())
    from .somnium2_lighting_hdr import Somnium2LightingArchive
    context.register_archive_codec(Somnium2LightingArchive())
    from .somnium2_lighting_cohort import LightingCohort
    context.register_archive_codec(LightingCohort())
    context.register_archive_codec(Somnium2AllLarge())
    from .somnium2_complete import Somnium2Sight
    context.register_archive_codec(Somnium2Sight())
    context.register_package_codec(Somnium2AllPhysical())
    for image in (Somnium2AllRaw, Somnium2AllBc1, Somnium2AllBc3, Somnium2AllBc7):
        context.register_image_codec(image())
    from .buried_native_graphics import (BuriedNativeArchive, BuriedNativeInlineRoot, BuriedNativeRoot, BuriedNativeRaw,
                                        BuriedNativeBc1, BuriedNativeBc3, BuriedNativeBc7)
    context.register_archive_codec(BuriedNativeArchive())
    context.register_archive_codec(BuriedNativeInlineRoot())
    context.register_package_codec(BuriedNativeRoot())
    for image in (BuriedNativeRaw, BuriedNativeBc1, BuriedNativeBc3, BuriedNativeBc7):
        context.register_image_codec(image())
    from .nosleep_complete import (NoSleepAllBundle, NoSleepAllInline, NoSleepAllLarge, NoSleepAllPhysical,
                                   NoSleepAllRaw, NoSleepAllBc1, NoSleepAllBc3, NoSleepAllBc7)
    for archive in (NoSleepAllBundle, NoSleepAllInline, NoSleepAllLarge):
        context.register_archive_codec(archive())
    context.register_package_codec(NoSleepAllPhysical())
    from .nosleep_builtin import NoSleepFixed, NoSleepFixedPhysical, NoSleepFixedBuiltin
    context.register_archive_codec(NoSleepFixed())
    context.register_package_codec(NoSleepFixedPhysical())
    context.register_package_codec(NoSleepFixedBuiltin())
    from .nosleep_builtin import NoSleepBuiltinPackage
    context.register_package_codec(NoSleepBuiltinPackage())
    from .nosleep_hdr import NoSleepHdrCapture
    context.register_archive_codec(NoSleepHdrCapture())
    from .somnium2_rgba_package import Somnium2RgbaPackage
    from .somnium2_rgba_image import Somnium2LosslessRgbaImage
    context.register_package_codec(Somnium2RgbaPackage())
    context.register_image_codec(Somnium2LosslessRgbaImage())
    from .letter_graphics_package import LetterGraphicsPackage
    from .letter_texture import LetterRgbaImage
    context.register_package_codec(LetterGraphicsPackage())
    context.register_image_codec(LetterRgbaImage())
    from .coffee2_graphics_package import Coffee2GraphicsPackage
    from .coffee2_rgba import Coffee2RgbaImage
    context.register_package_codec(Coffee2GraphicsPackage())
    context.register_image_codec(Coffee2RgbaImage())
    from .tina_complete_book import TinaCompleteBook
    from .tina_native import TinaNativePhysical, TinaNativeArchive, TinaNativeRaw, TinaNativeBc1, TinaNativeBc3
    context.register_format(TinaCompleteBook())
    from .tina_authored_names import TinaAuthoredNames
    context.register_format(TinaAuthoredNames())
    context.register_package_codec(TinaNativePhysical())
    context.register_archive_codec(TinaNativeArchive())
    for image in (TinaNativeRaw, TinaNativeBc1, TinaNativeBc3):
        context.register_image_codec(image())
    from .tina_rgba import TinaRgbaImage, TinaRgbaPhysical, TinaRgbaBundle
    context.register_image_codec(TinaRgbaImage())
    context.register_package_codec(TinaRgbaPhysical())
    context.register_archive_codec(TinaRgbaBundle())
    from .tina_ui import TinaUiFormat
    from .tina_ui_package import TinaRgbaUiPhysical
    context.register_format(TinaUiFormat())
    context.register_package_codec(TinaRgbaUiPhysical())
    from .tina_visible_notes_mixed import TinaMixedNotes, TinaCompleteNotebookPhysical
    context.register_format(TinaMixedNotes())
    context.register_package_codec(TinaCompleteNotebookPhysical())
    from .opus_rgba import OpusRgbaImage
    from .opus_localization import OpusLocalizationEnglish
    from .opus_native_package import OpusNativePackage as OpusCompleteNativePackage
    context.register_image_codec(OpusRgbaImage())
    context.register_format(OpusLocalizationEnglish())
    context.register_package_codec(OpusCompleteNativePackage())
    from .seabed_scenario_complete import SeaBedCompleteScenarioArchive
    context.register_archive_codec(SeaBedCompleteScenarioArchive())
    from .seabed_graphics_package import SeaBedGraphicsPackage
    from .seabed_images import (SeaBed2019PublicImage, SeaBed2019PatchPublicImage,
                                SeaBed2021PublicImage, SeaBed2022PublicImage)
    context.register_package_codec(SeaBedGraphicsPackage())
    context.register_image_codec(SeaBed2019PublicImage())
    context.register_image_codec(SeaBed2019PatchPublicImage())
    context.register_image_codec(SeaBed2021PublicImage())
    context.register_image_codec(SeaBed2022PublicImage())
    from .coffee1_rgba import Coffee1RgbaImage
    from .coffee1_graphics_package import Coffee1GraphicsPackage
    context.register_image_codec(Coffee1RgbaImage())
    context.register_package_codec(Coffee1GraphicsPackage())
    from .corpse_factory_native_package import CorpseFactoryNativePackage
    from .corpse_factory_rgba import CorpseFactoryRgbaImage
    from .corpse_factory_literals import CorpseFactoryLiterals
    from .corpse_factory_ui import CorpseFactoryUi
    context.register_package_codec(CorpseFactoryNativePackage())
    context.register_image_codec(CorpseFactoryRgbaImage())
    context.register_format(CorpseFactoryLiterals())
    context.register_format(CorpseFactoryUi())
    from .corpse_factory_ui_text import CorpseFactoryUiText
    context.register_format(CorpseFactoryUiText())
    from .please_happy_script import PleaseHappyScriptLiterals
    context.register_format(PleaseHappyScriptLiterals())
    from .please_happy_ui import PleaseHappyManagedText, PleaseHappyInitialText
    context.register_format(PleaseHappyManagedText())
    context.register_format(PleaseHappyInitialText())
    from .please_happy_package import PleaseHappyNativePackage
    from .please_happy_graphics import PleaseHappyRgbaImage
    host = context.host
    cancellation = Cancellation(lambda: host.invocation.cancellation.requested) if host is not None else None
    context.register_package_codec(PleaseHappyNativePackage(cancellation))
    context.register_archive_codec(WardVideoSidecar(cancellation))
    context.register_archive_codec(WardPlaceboMaskArchive(cancellation))
    context.register_archive_codec(WardManagedDisplayArchive(cancellation))
    context.register_image_codec(PleaseHappyRgbaImage(cancellation))
    from .investigations_cached_assets import InvestigationsCachedAllAssets
    from .investigations_compact import InvestigationsCompactImage
    from .investigations_compact_text import InvestigationsCompactText
    from .investigations_first_case import FirstCaseCompactText, InvestigationsFirstCase
    context.register_package_codec(InvestigationsFirstCase(cancellation))
    context.register_format(FirstCaseCompactText())
    from .investigations_first_case_localized import CompactStringTableText, InvestigationsFirstCaseLocalized
    context.register_format(CompactStringTableText())
    context.register_package_codec(InvestigationsFirstCaseLocalized(cancellation))
    context.register_package_codec(InvestigationsCachedAllAssets(cancellation))
    context.register_image_codec(InvestigationsCompactImage(cancellation))
    context.register_format(InvestigationsCompactText())
    from .rendered_nameplate_compact import CompactRenderedNameplates
    context.register_format(CompactRenderedNameplates())
    from .rendered_nameplate_compact import CompactEdgeworthProjection
    context.register_format(CompactEdgeworthProjection())
    for image in (NoSleepAllRaw, NoSleepAllBc1, NoSleepAllBc3, NoSleepAllBc7):
        context.register_image_codec(image())
    context.register_archive_codec(WillArchive())
    context.register_archive_codec(WillCaptionOriginal())
    context.register_package_codec(WillStoryPackage())
    context.register_format(WillPo())
    context.register_format(WillNamedPo())
    context.register_package_codec(WillNamedStory())
    context.register_image_codec(WillBc1())
    context.register_image_codec(WillBc3())
    context.register_image_codec(WillBc7())

    context.register_archive_codec(WillCrunchArchive())

    from .mermaid_localized_branch import JapaneseBranch
    context.register_package_codec(JapaneseBranch())
    from .mermaid_localized_branch import SimplifiedBranch
    context.register_package_codec(SimplifiedBranch())
    from .mermaid_localized_branch import TraditionalBranch
    context.register_package_codec(TraditionalBranch())

    from .mermaid_local_roles import EnglishLinks
    context.register_package_codec(EnglishLinks())
    from .mermaid_local_roles import JapaneseLinks
    context.register_package_codec(JapaneseLinks())
    from .mermaid_local_roles import SimplifiedLinks
    context.register_package_codec(SimplifiedLinks())
    from .mermaid_local_roles import TraditionalLinks
    context.register_package_codec(TraditionalLinks())

    from .mermaid_local_roles import EnglishNumeric
    context.register_package_codec(EnglishNumeric())
    from .mermaid_local_roles import JapaneseNumeric
    context.register_package_codec(JapaneseNumeric())
    from .mermaid_local_roles import SimplifiedNumeric
    context.register_package_codec(SimplifiedNumeric())
    from .mermaid_local_roles import TraditionalNumeric
    context.register_package_codec(TraditionalNumeric())

    from .exocolonist import IMAGES as ExocolonistImages, Package as ExocolonistGraphics
    context.register_package_codec(ExocolonistGraphics())
    for codec in ExocolonistImages:
        context.register_image_codec(codec())

    from .mermaid_local_roles import EnglishRoutes, JapaneseRoutes, SimplifiedRoutes, TraditionalRoutes
    for package in (EnglishRoutes, JapaneseRoutes, SimplifiedRoutes, TraditionalRoutes):
        context.register_package_codec(package())
