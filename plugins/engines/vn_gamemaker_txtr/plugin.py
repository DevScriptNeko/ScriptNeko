# SPDX-License-Identifier: GPL-3.0-only

from scriptneko.sdk import SingleFileArchiveCodec, RasterImageCodec
from .birth_archive import BirthArchive, BirthSafekeepingArchive, BirthDirectUiArchive, BirthExtraDisplayArchive
from .birth_border_labels import BirthBorderLabelsArchive
from .birth_navigation_prompts import BirthNavigationPrompts
from .birth_choice_captions import BirthChoiceCaptions
from .birth_keyboard_titles import BirthKeyboardTitles, BirthKeyboardTitleText
from .birth_shared_dialogue_roles import BirthSharedDialogueArchive, BirthSharedDialogueText
from .birth_per_call_roles import BirthPerCallArchive,birth_per_call_text
from .birth_ui_display_codec import BirthDisplayArchive, BirthDisplayText
from .birth_keyboard_comparison_codec import BirthKeyboardComparisonArchive, BirthKeyboardComparisonText
from .birth_flowchart_comparison_codec import BirthFlowchartComparisonArchive, BirthFlowchartComparisonText
from .birth_extended_ui_codec import BirthExtendedUiArchive, BirthExtendedUiText
from .birth_confirmation_descriptions_codec import BirthConfirmationDescriptionsArchive, BirthConfirmationDescriptionsText
from .birth_dual_title_codec import BirthFlowchartDisplayArchive, BirthFlowchartDisplayTitles
from .birth_control_title_codec import BirthFlowchartFamilyArchive, BirthFlowchartFamilyTitles
from .birth_timed import TimedArchive, Timed
from .birth_format import BirthVngen
from .prefix_archive import FixedPrefixArchive, FixedPrefixArchive8
from .prefix_image import FixedPrefixPNG
from .growing_archive import GrowingArchive8
from .growing_image import GrowingPNG


def setup(context):
    host = context.host
    checkpoint = (lambda: host.invocation.cancellation.check()) if host is not None else (lambda: None)
    context.register_archive_codec(FixedPrefixArchive())
    context.register_archive_codec(FixedPrefixArchive8())
    context.register_archive_codec(BirthArchive(checkpoint))
    context.register_archive_codec(BirthSafekeepingArchive(checkpoint))
    context.register_archive_codec(BirthDirectUiArchive(checkpoint))
    context.register_archive_codec(BirthExtraDisplayArchive(checkpoint))
    context.register_archive_codec(BirthBorderLabelsArchive(checkpoint))
    context.register_archive_codec(BirthNavigationPrompts(checkpoint))
    context.register_archive_codec(BirthChoiceCaptions(checkpoint))
    context.register_archive_codec(BirthKeyboardTitles(checkpoint))
    context.register_archive_codec(BirthSharedDialogueArchive(checkpoint))
    context.register_archive_codec(BirthPerCallArchive(checkpoint))
    context.register_archive_codec(BirthDisplayArchive(checkpoint))
    context.register_archive_codec(BirthKeyboardComparisonArchive(checkpoint))
    context.register_archive_codec(BirthFlowchartComparisonArchive(checkpoint))
    context.register_archive_codec(BirthExtendedUiArchive(checkpoint))
    context.register_archive_codec(BirthConfirmationDescriptionsArchive(checkpoint))
    context.register_archive_codec(BirthFlowchartDisplayArchive(checkpoint))
    context.register_archive_codec(BirthFlowchartFamilyArchive(checkpoint))
    context.register_archive_codec(TimedArchive(checkpoint))
    context.register_archive_codec(GrowingArchive8(checkpoint))
    context.register_archive_codec(SingleFileArchiveCodec('vn_gamemaker_txtr:loose', version='1.0.0'))
    context.register_image_codec(FixedPrefixPNG())
    context.register_image_codec(GrowingPNG(checkpoint))
    context.register_image_codec(RasterImageCodec('vn_gamemaker_txtr:raster', version='1.0.0'))
    context.register_format(BirthVngen())
    context.register_format(BirthKeyboardTitleText())
    context.register_format(BirthSharedDialogueText())
    context.register_format(birth_per_call_text())
    context.register_format(BirthDisplayText())
    context.register_format(BirthKeyboardComparisonText())
    context.register_format(BirthFlowchartComparisonText())
    context.register_format(BirthExtendedUiText())
    context.register_format(BirthConfirmationDescriptionsText())
    context.register_format(BirthFlowchartDisplayTitles())
    context.register_format(BirthFlowchartFamilyTitles())
    context.register_format(Timed())
