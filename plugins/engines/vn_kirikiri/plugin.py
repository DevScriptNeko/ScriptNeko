"""Local codec registration only. Game profiles are separate data packages."""
from scriptneko.sdk import RasterImageCodec

from .archive import XP3ArchiveCodec
from .seven_days_jpeg import SevenDaysJpeg
from .scenario import KagScenario
from .seven_days import SevenDaysEnglish
from .seven_days_choices import SevenDaysEnglishChoices
from .seven_days_guarded_lines import SevenDaysGuardedLines
from .seven_days_matched_controls import SevenDaysMatchedControlLines
from .seven_days_violet_guard import SevenDaysVoicedGameplayLines
from .seven_days_display_choice import SevenDaysDisplayChoice, SevenDaysDisplayChoicePackage
from .seven_days_config_ui import SevenDaysConfigUi
from .seven_days_dynamic_config_ui import SevenDaysDynamicConfigUi
from .seven_days_window_ui import SevenDaysWindowUi, SevenDaysWindowUiPackage
from .seven_days_font_selector import SevenDaysFontSelector, SevenDaysFontSelectorPackage
from .seven_days_speaker_captions import SevenDaysSpeakerCaptions
from .seven_days_speaker_links import SevenDaysSpeakerLinks
from .seven_days_japanese_paired_display import SevenDaysJapanesePairedDisplay
from .seven_days_japanese_ruby_context import SevenDaysJapaneseRubyContextExactAnchors
from .seven_days_japanese_empty_ruby import SevenDaysJapaneseEmptyRuby
from .seven_days_japanese_ruby_choice import SevenDaysJapaneseRubyChoice, SevenDaysJapaneseRubyChoicePackage
from .seven_days_japanese_matched_controls import JapaneseMatchedDisplay, JapaneseMatchedRuby, JapaneseMatchedChoice, JapaneseMatchedChoicePackage
from .seven_days_japanese_choice_cohort import JapaneseChoiceCohort, JapaneseChoiceCohortPackage
from .seven_days_static_literals import StaticJapanese
from .seven_days_boundary_literals import BoundaryJapanese
from .seven_days_linked_japanese import LinkedJapanese, LinkedPackage
from .seven_days_annotated_glyphs import Annotated, AnnotatedPackage
from .seven_days_layer_codec import SevenDaysLayers
from .chrono_jotter import ChronoJotterKag
from .chrono_jotter_extended import ExtendedChronoJotterKag
from .chrono_jotter_direct_ui import ChronoInterface
from .chrono_conditional_speakers import ChronoAdjacentRoles, ChronoExtendedRoles, ChronoInterfaceRoles
from .seabed_textasset import SeaBedKagTextAsset
from .seabed_titles import SeaBedEnglishTitles
from .seabed_publisher_cast import PublisherCastProjection
from .seabed_direct import DirectAttribution
from .tlg5 import Tlg5OpaqueAdditive, Tlg5Rgba
from .kunado_dictionary import StaticDictionary
from .kunado_package import KunadoEnglishPackage
from .kunado_linked_dictionary import LinkedKunadoDictionary, LinkedKunadoPunctuationDictionary
from .kunado_linked_package import LinkedKunadoPackage, LinkedKunadoPunctuationPackage
from .kunado_display_markers import LinkedDisplayMarkerDictionary, LinkedDisplayMarkerPackage
from .kunado_display_tables import DisplayTable
from .kunado_named_display import LinkedNativeDisplayNameDictionary, LinkedNativeDisplayNamePackage
from .kunado_chinese_text import ChineseDisplayTable, LinkedChineseStory
from .kunado_chinese_package import LinkedStockSimplifiedChinesePackage, LinkedStockTraditionalChinesePackage
from .wee3_legacy_archive import LegacyWee3Xp3
from .wee3_legacy_iend import LegacyWee3IendImage
from .wee3_legacy_iend_archive import LegacyWee3IendXp3
from .wee3_legacy_scenario import LegacyWee3Scenario
from .wee3_legacy_tips import LegacyWee3Tips


def setup(context):
    context.register_archive_codec(XP3ArchiveCodec())
    context.register_archive_codec(LegacyWee3Xp3())
    context.register_archive_codec(LegacyWee3IendXp3())
    context.register_format(KagScenario())
    context.register_format(SevenDaysEnglish())
    context.register_format(SevenDaysEnglishChoices())
    context.register_format(SevenDaysGuardedLines())
    context.register_format(SevenDaysMatchedControlLines())
    context.register_format(SevenDaysVoicedGameplayLines())
    context.register_format(SevenDaysDisplayChoice())
    context.register_format(SevenDaysConfigUi())
    context.register_format(SevenDaysDynamicConfigUi())
    context.register_format(SevenDaysWindowUi())
    context.register_package_codec(SevenDaysWindowUiPackage())
    context.register_format(SevenDaysFontSelector())
    context.register_format(SevenDaysSpeakerCaptions())
    context.register_format(SevenDaysSpeakerLinks())
    context.register_format(SevenDaysJapanesePairedDisplay())
    context.register_format(SevenDaysJapaneseRubyContextExactAnchors())
    context.register_format(SevenDaysJapaneseEmptyRuby())
    context.register_format(SevenDaysJapaneseRubyChoice())
    context.register_format(JapaneseMatchedDisplay())
    context.register_format(JapaneseMatchedRuby())
    context.register_format(JapaneseMatchedChoice())
    context.register_package_codec(SevenDaysFontSelectorPackage())
    context.register_package_codec(SevenDaysDisplayChoicePackage())
    context.register_package_codec(SevenDaysJapaneseRubyChoicePackage())
    context.register_package_codec(JapaneseMatchedChoicePackage())
    context.register_format(JapaneseChoiceCohort())
    context.register_package_codec(JapaneseChoiceCohortPackage())
    context.register_format(StaticJapanese())
    context.register_format(BoundaryJapanese())
    context.register_format(LinkedJapanese())
    context.register_package_codec(LinkedPackage())
    context.register_format(Annotated())
    context.register_package_codec(AnnotatedPackage())
    context.register_format(ChronoJotterKag())
    context.register_format(ExtendedChronoJotterKag())
    context.register_format(ChronoInterface())
    context.register_format(ChronoAdjacentRoles())
    context.register_format(ChronoExtendedRoles())
    context.register_format(ChronoInterfaceRoles())
    context.register_format(SeaBedKagTextAsset())
    context.register_format(SeaBedEnglishTitles())
    context.register_format(PublisherCastProjection())
    context.register_format(DirectAttribution())
    context.register_format(LegacyWee3Scenario())
    context.register_format(LegacyWee3Tips())
    context.register_format(StaticDictionary())
    context.register_package_codec(KunadoEnglishPackage())
    context.register_format(LinkedKunadoDictionary())
    context.register_format(LinkedKunadoPunctuationDictionary())
    context.register_package_codec(LinkedKunadoPackage())
    context.register_package_codec(LinkedKunadoPunctuationPackage())
    context.register_format(LinkedDisplayMarkerDictionary())
    context.register_package_codec(LinkedDisplayMarkerPackage())
    context.register_format(DisplayTable())
    context.register_format(LinkedNativeDisplayNameDictionary())
    context.register_package_codec(LinkedNativeDisplayNamePackage())
    context.register_format(ChineseDisplayTable())
    context.register_format(LinkedChineseStory())
    context.register_package_codec(LinkedStockSimplifiedChinesePackage())
    context.register_package_codec(LinkedStockTraditionalChinesePackage())
    context.register_image_codec(Tlg5Rgba())
    context.register_image_codec(SevenDaysLayers())
    context.register_image_codec(Tlg5OpaqueAdditive())
    context.register_image_codec(RasterImageCodec('vn_kirikiri:png', version='1.0.0'))
    context.register_image_codec(LegacyWee3IendImage())
    context.register_image_codec(RasterImageCodec('vn_kirikiri:jpeg', version='1.0.0'))
    context.register_image_codec(SevenDaysJpeg())
